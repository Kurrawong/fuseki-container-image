package image.datasetinfo;

import jakarta.servlet.http.*;
import java.io.*;
import java.nio.file.Path;
import java.lang.ref.WeakReference;
import java.util.*;
import org.apache.jena.cmd.CmdGeneral;
import org.apache.jena.fuseki.main.FusekiServer;
import org.apache.jena.fuseki.main.runner.ServerArgs;
import org.apache.jena.fuseki.main.sys.FusekiAutoModule;
import org.apache.jena.fuseki.server.*;
import org.apache.jena.rdf.model.Model;

/** Discovered only when the entrypoint adds the optional jar. */
public final class DatasetInfoModule implements FusekiAutoModule {
    private Path config;
    private Set<String> configServices = Set.of();

    @Override public String name() { return "Dataset provenance and status"; }

    @Override public void serverArgsPrepare(CmdGeneral cmd, ServerArgs args) {
        if (args.serverConfigFile != null && args.serverConfigModel == null)
            config = Path.of(args.serverConfigFile.replaceFirst("^file:", "")).toAbsolutePath();
    }

    @Override public void prepare(FusekiServer.Builder builder, Set<String> names, Model model) {
        // Fuseki snapshots these names BEFORE FMod_Admin imports configuration/.
        if (config != null && model != null) configServices = names;
    }

    @Override public void configured(FusekiServer.Builder builder, DataAccessPointRegistry registry, Model model) {
        // Bind the explicit config to actual startup DAP objects, not future services of the same name.
        // Don't keep removed services (or their graphs/indexes) alive.
        var fromConfig = new HashMap<String, WeakReference<DataAccessPoint>>();
        configServices.forEach(name -> fromConfig.put(name, new WeakReference<>(registry.get(name))));
        builder.addServlet(AdminAccess.ROUTE, new InfoServlet(Path.of(System.getenv("FUSEKI_BASE")), config, fromConfig));

        // FMod_UI has already selected its static base. Don't shadow --ui, webapp/, or other modules' UIs.
        String ui = builder.staticFileBase();
        if (ui != null && ui.startsWith("jar:file:") && ui.endsWith("/fuseki-server.jar!/webapp")) {
            builder.addServlet("", new StockEntry());
            builder.addServlet("/index.html", new StockEntry());
        }
    }

    static byte[] resource(String name) {
        try (var in = DatasetInfoModule.class.getResourceAsStream(name)) {
            return Objects.requireNonNull(in).readAllBytes();
        } catch (IOException ex) { throw new UncheckedIOException(ex); }
    }

    private static final class StockEntry extends HttpServlet {
        private final byte[] page = resource("/stock-index.html");
        @Override protected void doGet(HttpServletRequest req, HttpServletResponse res) throws IOException {
            res.setContentType("text/html;charset=UTF-8");
            res.setHeader("Cache-Control", "no-store");
            res.getOutputStream().write(page);
        }
    }
}
