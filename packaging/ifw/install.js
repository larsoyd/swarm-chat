function Component() {
    if (!installer.isInstaller())
        return;
    if (installer.isCommandLineInstance())
        checkTarget();
    else
        gui.pageById(QInstaller.ReadyForInstallation).entered.connect(function () { checkTarget(true); });
}

function checkTarget(goBack) {
    var dir = installer.value("TargetDir");
    // findPath includes hidden files but skips directories
    var folders = [".git", "badges", "_internal", "installerResources", "maintenancetool.app", "__pycache__"];
    if (installer.findPath("*", [dir]) || folders.some(function (name) {
        return installer.fileExists(dir + "/" + name);
    })) {
        var message = "Choose an empty directory for swarm-chat.";
        if (!installer.isCommandLineInstance())
            QMessageBox.warning("NonEmptyTarget", "swarm-chat", message, QMessageBox.Ok);
        if (goBack) {
            gui.clickButton(buttons.BackButton);
            return;
        }
        installer.setCanceled();
        throw new Error(message);
    }
}

Component.prototype.beginInstallation = function () {
    checkTarget();
    installer.setValue("LogFileName", "InstallationLog.txt");
};
