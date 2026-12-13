function Component() {
    if (!installer.isInstaller())
        return;
    if (installer.isCommandLineInstance())
        checkTarget();
    else {
        component.loaded.connect(addClientButtons);
        installer.setDefaultPageVisible(QInstaller.ComponentSelection, false);
        gui.pageById(QInstaller.ReadyForInstallation).entered.connect(function () { checkTarget(true); });
    }
}

function addClientButtons() {
    if (!installer.addWizardPageItem(component, "Clients", QInstaller.TargetDirectory))
        return;
    var buttons = component.userInterface("Clients");
    function useFolder(client) {
        var path = installer.value("HomeDir") + "/" + client + "/skills/swarm-chat";
        gui.pageById(QInstaller.TargetDirectory).TargetDirectoryLineEdit.text = installer.toNativeSeparators(path);
    }
    buttons.claude.clicked.connect(function () { useFolder(".claude"); });
    buttons.codex.clicked.connect(function () { useFolder(".agents"); });
    buttons.gemini.clicked.connect(function () { useFolder(".gemini"); });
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
