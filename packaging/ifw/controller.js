function Controller() {
    if (!installer.isInstaller())
        return;
    // IFW can log to the default target before a requested path passes validation
    installer.setValue("LogFileName", installer.value("InstallerFilePath") + "/log");
    installer.setMessageBoxAutomaticAnswer("OverwriteTargetDirectory", QMessageBox.No);
}
