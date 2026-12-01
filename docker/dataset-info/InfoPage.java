package image.datasetinfo;

import java.io.PrintWriter;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.util.*;

/** Server-rendered; no JS, fetches, or untrusted HTML. */
final class InfoPage {
    private static final String[] PAGE = new String(DatasetInfoModule.resource("/page.html"), StandardCharsets.UTF_8).split("<!-- content -->");
    static void write(Map<String,Object> data, PrintWriter out) {
        out.print(PAGE[0]);
        if (data.get("service") instanceof String name) {
            out.print("<p><a href=\"../#/\">Datasets</a> / " + escape(name) + "</p><h1>Provenance: " + escape(name) + "</h1>");
        } else out.print("<h1>Dataset provenance</h1>");
        if (data.get("services") instanceof List<?> rows) {
            out.print("<h2>Registered services</h2><ul>");
            for (Object row : rows) {
                var r = (Map<?,?>)row;
                String name = (String)r.get("service");
                out.print("<li>");
                if (InfoServlet.safeName(name)) out.print("<a href=\"?service=" + URLEncoder.encode(name, StandardCharsets.UTF_8) + "\">" + escape(name) + "</a>");
                else out.print("[redacted]");
                out.print(Boolean.TRUE.equals(r.get("accepting_requests")) ? " — accepting requests" : " — not accepting requests");
            }
            out.print("</ul>");
        }
        if (data.containsKey("generation")) {
            out.print("<h2>Recorded generation</h2><p>File and directory names omit parent paths. The triples graph applies only to triples inputs; quads retain their graphs. Blank graph means default graph.</p>");
            value(out, data.get("generation"));
        }
        if (data.containsKey("maintenance")) {
            out.print("<h2>Recorded maintenance</h2><p>Bounded directory sample, not necessarily the most recent runs.</p>");
            value(out, data.get("maintenance"));
        }
        if (data.containsKey("service")) {
            out.print("<details><summary>Live dataset details</summary><dl>");
            data.forEach((k,v) -> { if (!Set.of("service", "generation", "maintenance", "fuseki_version", "uptime_seconds").contains(k)) field(out,k,v); });
            out.print("</dl></details>");
        }
        if (Boolean.TRUE.equals(data.get("services_truncated"))) out.print("<p>Service list truncated.</p>");
        out.print(PAGE[1]);
    }
    private static void field(PrintWriter out, String key, Object v) {
        out.print("<dt>" + escape(key.replace('_',' ')) + "</dt><dd>"); value(out,v); out.print("</dd>");
    }
    private static void value(PrintWriter out, Object v) {
        if (v instanceof Map<?,?> map) {
            out.print("<dl>"); map.forEach((k,x) -> field(out,k.toString(),x)); out.print("</dl>");
        } else if (v instanceof List<?> list) {
            if (list.isEmpty()) out.print("None recorded in sample");
            for (Object item : list) {
                var m = (Map<?,?>)item;
                Object label = m.containsKey("source_file") ? m.get("source_file") : m.containsKey("endpoint") ? m.get("endpoint") : m.get("run_id");
                out.print("<details><summary>" + escape(Objects.toString(label, "Record")) + "</summary>");
                value(out, item); out.print("</details>");
            }
        } else out.print(escape(Objects.toString(v, "—")));
    }
    private static String escape(String text) {
        return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\"", "&quot;").replace("'", "&#39;");
    }
}
