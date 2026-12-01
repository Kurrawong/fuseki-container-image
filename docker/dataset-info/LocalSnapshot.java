package image.datasetinfo;

import com.google.gson.*;
import com.google.gson.reflect.TypeToken;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.*;
import java.util.concurrent.*;

/** Alpine Corretto doesn't implement SecureDirectoryStream. Use the image's Python
 * openat support; no shell, inherited environment, writable cache or server process. */
final class LocalSnapshot {
    private static final Path READER = Path.of(System.getenv("FUSEKI_HOME"), "optional", "reader.py");
    private static final Semaphore SLOTS = new Semaphore(2);
    private static final Gson JSON = new GsonBuilder().setObjectToNumberStrategy(ToNumberPolicy.LONG_OR_DOUBLE).create();
    private static final int MAX_OUTPUT = 192 * 1024;

    static Map<String,Object> read(Path store, Path config) {
        if (!SLOTS.tryAcquire()) return Map.of("snapshot_status", "reader busy; refresh to retry");
        Process child = null;
        try {
            var builder = new ProcessBuilder("/usr/bin/python3", "-I", "-B", READER.toString());
            builder.environment().clear();
            child = builder.redirectError(ProcessBuilder.Redirect.DISCARD).start();
            try (var input = child.getOutputStream()) {
                String args = JSON.toJson(new String[]{Objects.toString(store, null), Objects.toString(config, null)});
                input.write(args.getBytes(StandardCharsets.UTF_8));
            }
            var stream = child.getInputStream();
            var task = new FutureTask<>(() -> { try (stream) { return stream.readNBytes(MAX_OUTPUT + 1); } });
            Thread.startVirtualThread(task);
            if (child.waitFor(3, TimeUnit.SECONDS) && child.exitValue() == 0) {
                var output = task.get(1, TimeUnit.SECONDS);
                if (output.length <= MAX_OUTPUT)
                    return JSON.fromJson(new String(output, StandardCharsets.UTF_8), new TypeToken<Map<String,Object>>(){});
            }
        } catch (InterruptedException ex) { Thread.currentThread().interrupt(); }
        catch (IOException | ExecutionException | TimeoutException | JsonParseException ignored) {}
        finally {
            if (child != null && child.isAlive()) {
                // Even a blocked volume must not cause an unbounded queue of readers.
                child.onExit().thenRun(SLOTS::release);
                child.destroyForcibly();
            } else SLOTS.release();
        }
        return Map.of("snapshot_status", "reader unavailable or limit exceeded");
    }
}
