import java.nio.file.Files;
import java.nio.file.Path;
import org.apache.jena.riot.Lang;
import org.apache.jena.riot.RDFLanguages;
import org.apache.jena.riot.RDFParser;
import org.apache.jena.riot.RiotParseException;
import org.apache.jena.riot.SysRIOT;
import org.apache.jena.riot.system.ErrorHandler;
import org.apache.jena.riot.system.StreamRDFWriter;

// Unlike the RIOT CLI's generic failure code, 42 means a parser diagnostic only.
class NormalizeInput {
    public static void main(String[] args) throws Exception {
        boolean strict = Boolean.parseBoolean(args[0]);
        SysRIOT.setStrictMode(strict);
        var diagnostics = new ErrorHandler() {
            public void warning(String message, long line, long col) {
                // RIOT --strict --check still reports warnings without failing.
                System.err.println(SysRIOT.fmtMessage(message, line, col));
            }
            public void error(String message, long line, long col) {
                throw new RiotParseException(message, line, col);
            }
            public void fatal(String message, long line, long col) {
                error(message, line, col);
            }
        };
        try (var in = Files.newInputStream(Path.of(args[3]));
             var out = Files.newOutputStream(Path.of(args[4]))) {
            var writer = StreamRDFWriter.getWriterStream(out, args[5].equals("nt") ? Lang.NT : Lang.NQ);
            RDFParser.create().source(in).lang(RDFLanguages.nameToLang(args[1])).base(args[2])
                .strict(strict).checking(strict)
                .errorHandler(diagnostics)
                .parse(writer);
        } catch (RiotParseException rejected) {
            if (rejected.getSuppressed().length != 0) throw rejected;
            System.err.println(rejected.getMessage());
            System.exit(42);
        }
    }
}
