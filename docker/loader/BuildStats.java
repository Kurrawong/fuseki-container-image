import java.util.LinkedHashSet;
import java.util.List;

import org.apache.jena.graph.Graph;
import org.apache.jena.graph.NodeFactory;
import org.apache.jena.sparql.core.Quad;
import org.apache.jena.system.Txn;
import org.apache.jena.tdb2.TDB2Factory;
import org.apache.jena.tdb2.solver.stats.Stats;
import org.apache.jena.tdb2.solver.stats.StatsCollector;

// tdb2.tdbstats can target the default graph or the named-graph union, but not both.
class BuildStats {
    public static void main(String[] args) {
        var dataset = TDB2Factory.connectDataset(args[0]);
        try {
            Txn.executeRead(dataset, () -> {
                var dsg = dataset.asDatasetGraph();
                var selectors = List.of(args).subList(1, args.length);
                var union = selectors.contains("combined") || selectors.contains("union")
                        || selectors.stream().anyMatch(s -> Quad.isUnionGraph(NodeFactory.createURI(s)));
                var graphs = new LinkedHashSet<Graph>();
                if (selectors.contains("combined") || selectors.contains("default")) {
                    graphs.add(dsg.getDefaultGraph());
                }
                if (union) {
                    graphs.add(dsg.getUnionGraph());
                } else {
                    for (var selector : selectors) {
                        if (!selector.equals("default")) {
                            graphs.add(dsg.getGraph(NodeFactory.createURI(selector)));
                        }
                    }
                }
                var stats = new StatsCollector();
                var ordered = List.copyOf(graphs);
                for (int i = 0; i < ordered.size(); i++) {
                    record(stats, ordered.get(i), ordered.subList(0, i));
                }
                Stats.write(System.out, stats.results());
            });
        } finally {
            dataset.close();
        }
    }

    private static void record(StatsCollector stats, Graph graph, List<Graph> alreadyCounted) {
        var triples = graph.find();
        try {
            triples.forEachRemaining(t -> {
                for (var previous : alreadyCounted) {
                    if (previous.contains(t)) {
                        return;
                    }
                }
                stats.record(null, t.getSubject(), t.getPredicate(), t.getObject());
            });
        } finally {
            triples.close();
        }
    }
}
