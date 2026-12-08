// Adapted from Kurrawong/spatial-indexer (20295cd); see LICENSE (MIT).
package com.zazuko.spatialindexer;

import java.nio.file.Files;
import java.nio.file.Path;
import org.apache.commons.cli.DefaultParser;
import org.apache.commons.cli.Option;
import org.apache.commons.cli.Options;
import org.apache.jena.geosparql.spatial.index.v2.SpatialIndexIoKryo;
import org.apache.jena.tdb2.TDB2Factory;

public final class SpatialIndexer {
    public static void main(String[] args) throws Exception {
        var options = new Options();
        options.addOption(Option.builder("d").longOpt("dataset").hasArg().required().get());
        options.addOption(Option.builder("i").longOpt("index").hasArg().required().get());
        options.addOption(Option.builder("s").longOpt("srs").hasArg().get());
        var line = new DefaultParser().parse(options, args);
        if (!line.getArgList().isEmpty()) throw new IllegalArgumentException("Unexpected arguments: " + line.getArgList());
        var store = Path.of(line.getOptionValue("dataset"));
        try (var dirs = Files.list(store)) {
            if (dirs.noneMatch(p -> Files.isDirectory(p) && p.getFileName().toString().matches("Data-[0-9]+")))
                throw new IllegalArgumentException("Not an existing TDB2 store: " + store);
        }
        var requested = Path.of(line.getOptionValue("index")).toAbsolutePath();
        if (!Files.notExists(requested, java.nio.file.LinkOption.NOFOLLOW_LINKS))
            throw new IllegalArgumentException("Spatial index destination is occupied: " + requested);
        var index = requested.getParent().toRealPath().resolve(requested.getFileName());
        for (var part : index) {
            if (part.toString().startsWith("Data-"))
                throw new IllegalArgumentException("Spatial index overlaps TDB2 data: " + index);
        }
        var dataset = TDB2Factory.connectDataset(store.toString());
        try {
            // setupSpatialIndex would silently reuse an existing index. Rebuild
            // instead; Jena 6.3 selects the most frequent SRS or falls back to CRS84.
            SpatialIndexIoKryo.buildSpatialIndex(dataset, line.getOptionValue("srs"), index);
        } finally {
            dataset.close();
        }
    }
}
