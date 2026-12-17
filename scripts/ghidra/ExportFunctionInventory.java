// Export a conservative native function inventory for static research.
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.FunctionIterator;
import java.io.File;
import java.io.PrintWriter;
import java.io.FileWriter;
import java.util.Set;
import java.util.TreeSet;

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
            writer.println("entry\tname\tbody_bytes\tthunk\texternal\tprototype\tdecompile_status\tdirect_callees");
            FunctionIterator functions = currentProgram.getFunctionManager().getFunctions(true);
            while (functions.hasNext()) {
                Function function = functions.next();
                total++;
                String name = function.getName();
                String prototype = function.getSignature().getPrototypeString();
                long bodyBytes = function.getBody().getNumAddresses();
                boolean target = name.matches(
                    ".*(JNI_OnLoad|NativeInit|GL2JNILib_(init|step|setPaths|resize)|"
                    + "GameInstaller|GDRMPolicy|NIAP_1(GetCRMUrl|GetCRMFeed|GetAccessToken|GetUserCredential)|"
                    + "FUN_(0058f954|00597b2c|00591f84|00289d18|0060f2c0|005878ac|"
                    + "0060eed0|0060f450|00285800|00285a10|0060f5fc|00587890|"
                    + "004322c4|004323b0|00432604|00432728|0028558c|00289f54|00289fbc|"
                    + "005875cc|005875e8|005878c8|0058f8b0|0058750c|005977c0|006a9950|"
                    + "006af308|00588dbc|005913a4|00591ed8|0060cb68|0060cf14|0060f034|"
                    + "00607ee8|006086cc|006086d8|006086e4|0060c868|0060e640)).*"
                );
                String status = "not_selected";
                String callees = "";
                if (target && selected < 100 && !function.isExternal()) {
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
                    boolean traceCalls = name.matches(
                        ".*(JNI_OnLoad|NativeInit|GL2JNILib_(init|step|setPaths|resize)|"
                        + "GDRMPolicy_(processServer|nativeAllow)|GameInstaller_(initNative|nativeStart)|"
                        + "NIAP_1(GetCRMUrl|GetCRMFeed|GetAccessToken|GetUserCredential)|"
                        + "FUN_(0058f954|00597b2c|00591f84|00289d18|0060f2c0|005878ac|"
                        + "0060eed0|0060f450|00285800|00285a10|0060f5fc|00587890|"
                        + "004322c4|004323b0|00432604|00432728|0028558c|00289f54|00289fbc|"
                        + "005875cc|005875e8|005878c8|0058f8b0|0058750c|005977c0|006a9950|"
                        + "006af308|00588dbc|005913a4|00591ed8|0060cb68|0060cf14|0060f034|"
                        + "00607ee8|006086cc|006086d8|006086e4|0060c868|0060e640)).*"
                    );
                    if (traceCalls) {
                        try {
                            Set<Function> targets = function.getCalledFunctions(monitor);
                            TreeSet<String> names = new TreeSet<String>();
                            for (Function targetFunction : targets) {
                                if (names.size() >= 100) {
                                    break;
                                }
                                names.add(targetFunction.getName());
                            }
                            callees = String.join(";", names);
                        } catch (Exception callError) {
                            callees = "call_graph_unresolved";
                        }
                    }
                }
                writer.printf(
                    "%s\t%s\t%d\t%b\t%b\t%s\t%s\t%s%n",
                    function.getEntryPoint(), clean(name), bodyBytes,
                    function.isThunk(), function.isExternal(),
                    clean(prototype), status, clean(callees)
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
