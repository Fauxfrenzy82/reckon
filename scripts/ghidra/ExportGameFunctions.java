import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.app.script.GhidraScript;
import ghidra.program.model.listing.Data;
import ghidra.program.model.listing.DataIterator;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.FunctionIterator;
import ghidra.program.model.listing.FunctionManager;
import ghidra.program.model.symbol.Reference;
import ghidra.program.model.symbol.ReferenceIterator;

import java.io.File;
import java.io.FileWriter;
import java.io.IOException;
import java.io.PrintWriter;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;

// Targeted xref-based decompilation; no native code is executed.
public class ExportGameFunctions extends GhidraScript {
    private static final Pattern KEYWORDS = Pattern.compile(
        "(?i)(Vulkan|Jet-gpu|Jet-draw|Jet-scene|SPIR-V|MetaShader|Prewarm|" +
        "AssetPack|vehicle|car|physics|collision|race|track|nitro|drift|" +
        "steer|suspension|wheel|tire|shader|froxel|impostor|skinning|" +
        "camera|engine|boost|lap|damage|opponent|matchmaking|garage|" +
        "upgrade|progression|multiplayer|render|texture|mesh|road)"
    );
    private static final int MAX_DECOMPILE = 120;
    private static final int DECOMPILE_TIMEOUT_SECONDS = 30;
    private static final int MAX_CODE_CHARS = 60000;

    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        File output = new File(args.length > 0 ? args[0] : "ghidra-analysis");
        if (!output.exists() && !output.mkdirs()) {
            throw new IOException("Could not create output directory: " + output);
        }

        Map<Function, Set<String>> candidates = new HashMap<>();
        int matchedStrings = 0;
        DataIterator dataIterator = currentProgram.getListing().getDefinedData(true);
        while (dataIterator.hasNext()) {
            monitor.checkCancelled();
            Data data = dataIterator.next();
            if (!data.hasStringValue()) {
                continue;
            }
            Object value = data.getValue();
            if (!(value instanceof String)) {
                continue;
            }
            String text = (String) value;
            if (!KEYWORDS.matcher(text).find()) {
                continue;
            }
            matchedStrings++;
            ReferenceIterator references =
                currentProgram.getReferenceManager().getReferencesTo(data.getAddress());
            while (references.hasNext()) {
                Reference reference = references.next();
                Function function = currentProgram.getFunctionManager()
                    .getFunctionContaining(reference.getFromAddress());
                if (function != null) {
                    candidates.computeIfAbsent(function, key -> new LinkedHashSet<>())
                        .add(text);
                }
            }
        }

        FunctionManager functionManager = currentProgram.getFunctionManager();
        List<Function> functions = new ArrayList<>();
        FunctionIterator functionIterator = functionManager.getFunctions(true);
        while (functionIterator.hasNext()) {
            monitor.checkCancelled();
            functions.add(functionIterator.next());
        }

        File functionIndex = new File(output, "function-index.tsv");
        try (PrintWriter writer = new PrintWriter(new FileWriter(functionIndex))) {
            writer.println(
                "name\tentry\tbytes\tparameters\treturn_type\tcalling_convention\tthunk\texternal"
            );
            for (Function function : functions) {
                writer.println(
                    clean(function.getName()) + "\t" +
                    function.getEntryPoint() + "\t" +
                    function.getBody().getNumAddresses() + "\t" +
                    function.getParameterCount() + "\t" +
                    clean(function.getReturnType().getName()) + "\t" +
                    clean(function.getCallingConventionName()) + "\t" +
                    function.isThunk() + "\t" +
                    function.isExternal()
                );
            }
        }

        List<Map.Entry<Function, Set<String>>> orderedCandidates =
            new ArrayList<>(candidates.entrySet());
        orderedCandidates.sort(
            Comparator.<Map.Entry<Function, Set<String>>>comparingInt(
                entry -> entry.getValue().size()
            ).reversed()
        );

        File xrefFile = new File(output, "keyword-string-xrefs.tsv");
        try (PrintWriter writer = new PrintWriter(new FileWriter(xrefFile))) {
            writer.println("function\tentry\tstring_reference_count\tstrings");
            for (Map.Entry<Function, Set<String>> entry : orderedCandidates) {
                writer.println(
                    clean(entry.getKey().getName()) + "\t" +
                    entry.getKey().getEntryPoint() + "\t" +
                    entry.getValue().size() + "\t" +
                    clean(String.join(" | ", entry.getValue()))
                );
            }
        }

        DecompInterface decompiler = new DecompInterface();
        decompiler.openProgram(currentProgram);
        int decompiled = 0;
        int failed = 0;
        File pseudocode = new File(output, "selected-functions.c");
        try (PrintWriter writer = new PrintWriter(new FileWriter(pseudocode))) {
            int count = Math.min(MAX_DECOMPILE, orderedCandidates.size());
            for (int index = 0; index < count; index++) {
                monitor.checkCancelled();
                Function function = orderedCandidates.get(index).getKey();
                writer.println("/* -------------------------------------------------- */");
                writer.println(
                    "/* " + clean(function.getName()) + " @ " +
                    function.getEntryPoint() + " */"
                );
                writer.println(
                    "/* String references: " +
                    clean(String.join(" | ", orderedCandidates.get(index).getValue())) +
                    " */"
                );
                DecompileResults result = decompiler.decompileFunction(
                    function, DECOMPILE_TIMEOUT_SECONDS, monitor
                );
                if (result.decompileCompleted() && result.getDecompiledFunction() != null) {
                    String code = result.getDecompiledFunction().getC();
                    if (code.length() > MAX_CODE_CHARS) {
                        code = code.substring(0, MAX_CODE_CHARS) +
                            "\n/* truncated by audit exporter */\n";
                    }
                    writer.println(code);
                    decompiled++;
                } else {
                    writer.println(
                        "/* DECOMPILATION_FAILED: " + clean(result.getErrorMessage()) + " */"
                    );
                    failed++;
                }
                writer.println();
            }
        } finally {
            decompiler.dispose();
        }

        File summary = new File(output, "ghidra-analysis-summary.md");
        try (PrintWriter writer = new PrintWriter(new FileWriter(summary))) {
            writer.println("# Ghidra native engine analysis");
            writer.println();
            writer.println("- Program: " + currentProgram.getName());
            writer.println("- Language: " + currentProgram.getLanguage().getLanguageID());
            writer.println("- Functions discovered: " + functions.size());
            writer.println("- Keyword-bearing strings: " + matchedStrings);
            writer.println("- Functions referencing keyword strings: " + candidates.size());
            writer.println("- Selected functions decompiled: " + decompiled);
            writer.println("- Selected function decompilation failures: " + failed);
            writer.println("- Candidate cap: " + MAX_DECOMPILE);
            writer.println();
            writer.println("The index and pseudocode are static analysis outputs, not runtime traces.");
        }

        println("Ghidra function count: " + functions.size());
        println("Keyword-bearing strings: " + matchedStrings);
        println("Candidate functions: " + candidates.size());
        println("Selected decompilations succeeded: " + decompiled);
        println("Selected decompilations failed: " + failed);
    }

    private String clean(String value) {
        if (value == null) {
            return "";
        }
        return value.replace('\t', ' ').replace('\r', ' ').replace('\n', ' ');
    }
}
