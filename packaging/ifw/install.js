function Component() {
    if (installer.isInstaller() && installer.isCommandLineInstance())
        checkTarget();
}

function checkTarget() {
    var dir = installer.value("TargetDir");
    // findPath includes hidden files but skips directories
    var folders = [".git", "badges", "_internal", "installerResources", "maintenancetool.app", "__pycache__"];
    if (installer.findPath("*", [dir]) || folders.some(function (name) {
        return installer.fileExists(dir + "/" + name);
    })) {
        var message = "Choose an empty directory for swarm-chat.";
        if (!installer.isCommandLineInstance())
            QMessageBox.warning("NonEmptyTarget", "swarm-chat", message, QMessageBox.Ok);
        installer.setCanceled();
        throw new Error(message);
    }
}

Component.prototype.beginInstallation = checkTarget;
