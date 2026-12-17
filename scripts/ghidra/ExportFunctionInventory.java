// Export a conservative native function inventory for static research.
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.FunctionIterator;
import java.io.File;
import java.io.PrintWriter;
import java.io.FileWriter;

public class ExportFunctionInventory extends GhidraScript {
    private String clean(String value) {
        return value.replace("\t", " ").replace("\n", " ").replace("\r", " ");
    }

    @Override
    public void run() throws Exception {
        String outputPath = getScriptArgs()[0];
        File output = new File(outputPath);
        File parent = output.getParentFile();
        if (parent != null) {
            parent.mkdirs();
        }

        DecompInterface decompiler = new DecompInterface();
        decompiler.openProgram(currentProgram);
        int total = 0;
        int selected = 0;
        int completed = 0;
        try (PrintWriter writer = new PrintWriter(new FileWriter(output))) {
            writer.println("entry\tname\tbody_bytes\tthunk\texternal\tprototype\tdecompile_status");
            FunctionIterator functions = currentProgram.getFunctionManager().getFunctions(true);
            while (functions.hasNext()) {
                Function function = functions.next();
                total++;
                String name = function.getName();
                String prototype = function.getSignature().getPrototypeString();
                long bodyBytes = function.getBody().getNumAddresses();
                boolean target = name.matches(
                    ".*(JNI_OnLoad|NativeInit|GL2JNILib_(init|step|setPaths|resize)|GameInstaller|GDRMPolicy|GameAPI|NIAP|Asset|Load).*"
                );
                String status = "not_selected";
                if (target && selected < 300 && !function.isExternal()) {
                    selected++;
                    DecompileResults result = decompiler.decompileFunction(
                        function, 20, monitor
                    );
                    if (result != null && result.decompileCompleted()) {
                        completed++;
                        status = "decompiled";
                    } else {
                        status = "decompile_incomplete";
                    }
                }
                writer.printf(
                    "%s\t%s\t%d\t%b\t%b\t%s\t%s%n",
                    function.getEntryPoint(), clean(name), bodyBytes,
                    function.isThunk(), function.isExternal(),
                    clean(prototype), status
                );
            }
            writer.printf("# totals\t%d\tselected=%d\tdecompiled=%d%n",
                total, selected, completed);
        } finally {
            decompiler.dispose();
        }
        println("Exported " + total + " functions; selected " + selected
            + " for decompiler validation; " + completed + " decompiled successfully.");
    }
}
