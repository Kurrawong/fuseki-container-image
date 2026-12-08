package image.datasetinfo;

import com.google.gson.GsonBuilder;
import jakarta.servlet.http.*;
import java.io.*;
import java.lang.ref.WeakReference;
import java.nio.file.Path;
import java.util.*;
import org.apache.jena.fuseki.Fuseki;
import org.apache.jena.fuseki.server.*;
import org.apache.jena.query.text.DatasetGraphText;
import org.apache.jena.tdb2.store.DatasetGraphSwitchable;

final class InfoServlet extends HttpServlet {
    private final Path base, config;
    private final Map<String,WeakReference<DataAccessPoint>> fromConfig;
    private static final int MAX_SERVICES = 128;
    private static final com.google.gson.Gson JSON = new GsonBuilder().serializeNulls().create();

    InfoServlet(Path base, Path config, Map<String,WeakReference<DataAccessPoint>> fromConfig) {
        this.base = base; this.config = config; this.fromConfig = fromConfig;
    }

    @Override protected void service(HttpServletRequest req, HttpServletResponse res) throws IOException {
        res.setHeader("Cache-Control", "no-store");
        res.addHeader("Vary", "Accept");
        res.setHeader("Cross-Origin-Resource-Policy", "same-origin");
        res.setHeader("X-Content-Type-Options", "nosniff");
        res.setHeader("Referrer-Policy", "no-referrer");
        res.setHeader("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'");
        // FMod_Shiro installs its /* filter before dispatch. Require its request-bound
        // subject even if a custom URL chain permits anonymous or non-admin access.
        // Jetty's stock CORS filter reflects Origin with credentials. This is an admin
        // document, not a CORS API. Normal same-origin GET/navigation needs no Origin.
        if (req.getHeader("Origin") != null) { res.setStatus(403); return; }
        if (!AdminAccess.allowed(req)) {
            res.setStatus(403); return;
        }
        if (!req.getMethod().equals("GET")) { res.setHeader("Allow", "GET"); res.setStatus(405); return; }
        var registry = DataAccessPointRegistry.get(getServletContext());
        String name = req.getParameter("service");
        if (req.getParameterMap().size() != (name == null ? 0 : 1) || (name != null &&
                (!safeName(name) || req.getParameterValues("service").length != 1))) { res.setStatus(400); return; }
        var data = new LinkedHashMap<String,Object>();
        data.put("fuseki_version", Fuseki.VERSION);
        data.put("uptime_seconds", Fuseki.serverUptimeSeconds());
        if (name == null) {
            data.put("registered_count", registry.size());
            var rows = new ArrayList<Map<String,Object>>();
            for (String key : registry.keys()) {
                if (rows.size() == MAX_SERVICES) { data.put("services_truncated", true); break; }
                var dap = registry.get(key);
                if (dap != null) rows.add(live(dap));
            }
            rows.sort(Comparator.comparing(row -> row.get("service").toString()));
            data.put("services", rows);
        } else {
            var dap = registry.get(name); // exact registry key ONLY; never a filesystem name
            if (dap == null || !dap.getName().equals(name)) { res.setStatus(404); return; }
            data.putAll(live(dap));
            endpoints(data, dap.getDataService());
            var startup = fromConfig.get(name);
            Path assembler = startup != null && startup.get() == dap ? config : null;
            Path permittedStore = null;
            var graph = dap.getDataService().getDataset();
            // Only unwrap Jena's known text decorator. GeoAssembler returns its base.
            if (graph instanceof DatasetGraphText text) {
                data.put("observed_wrapper", "Jena text dataset");
                graph = text.getWrapped();
            }
            if (graph instanceof DatasetGraphSwitchable tdb && !tdb.getLocation().isMem()) {
                data.put("observed_storage", "disk TDB2");
                Path store = Path.of(tdb.getLocation().getDirectoryPath()).toAbsolutePath();
                if (store.startsWith(base) && !store.equals(base) && store.equals(store.normalize())) {
                    permittedStore = store;
                } else data.put("receipt_status", "outside permitted base");
            } else data.put("receipt_status", "unknown (no recognized local disk TDB2 store)");
            if (permittedStore != null || assembler != null) data.putAll(LocalSnapshot.read(permittedStore, assembler));
        }
        if (Optional.ofNullable(req.getHeader("Accept")).orElse("").contains("application/json")) {
            res.setContentType("application/json;charset=UTF-8");
            JSON.toJson(data, res.getWriter());
        } else {
            res.setContentType("text/html;charset=UTF-8");
            InfoPage.write(data, res.getWriter());
        }
    }

    private static void endpoints(Map<String,Object> data, DataService service) {
        var rows = new ArrayList<>();
        data.put("endpoints", rows);
        for (var op : service.getOperations()) {
            for (var endpoint : service.getEndpoints(op)) {
                if (rows.size() == 32) { data.put("endpoints_truncated", true); return; }
                String name = endpoint.getName();
                rows.add(Map.of("operation", op.getName().matches("[\\w-]{1,32}") ? op.getName() : "[redacted]",
                        "endpoint", name.isEmpty() ? "(dataset URL)" : safeName("/" + name) ? name : "[redacted]"));
            }
        }
    }

    static boolean safeName(String name) {
        return name.length() <= 256 && name.matches("/[A-Za-z0-9._~/-]*") && !name.contains("..");
    }

    private static Map<String,Object> live(DataAccessPoint dap) {
        var service = dap.getDataService();
        return Map.of("service", safeName(dap.getName()) ? dap.getName() : "[redacted]",
                "accepting_requests", service.isAcceptingRequests(), "active_requests", dap.requestCount());
    }
}
