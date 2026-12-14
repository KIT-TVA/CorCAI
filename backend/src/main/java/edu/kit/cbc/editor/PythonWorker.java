package edu.kit.cbc.editor;

import io.micronaut.context.env.Environment;
import java.io.IOException;
import java.net.URISyntaxException;
import java.nio.file.Path;

/** Launch a bundled Python module from the class directory or packaged application. */
public final class PythonWorker {
    private PythonWorker() {}

    public static Process start(Environment environment, String module) throws IOException, URISyntaxException {
        var location = PythonWorker.class.getProtectionDomain().getCodeSource().getLocation().toURI();
        String launcher = "import runpy,sys;sys.path.insert(0,sys.argv.pop(1));"
            + "runpy.run_module(sys.argv.pop(1),run_name='__main__')";
        var builder = new ProcessBuilder(environment.getProperty("orchestrator.python-executable", String.class, "python3"),
            "-I", "-B", "-u", "-c", launcher, Path.of(location).toString(), module);
        builder.environment().put("CLASSPATH", System.getProperty("java.class.path"));
        builder.environment().put("JAVA_HOME", System.getProperty("java.home"));
        return builder.redirectError(ProcessBuilder.Redirect.INHERIT).start();
    }
}
