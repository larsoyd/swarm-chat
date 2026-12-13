function Controller() {
    if (!installer.isInstaller())
        return;
    // IFW can log to the default target before a requested path passes validation
    installer.setValue("LogFileName", installer.value("InstallerFilePath") + "/log");
    installer.setMessageBoxAutomaticAnswer("OverwriteTargetDirectory", QMessageBox.No);
}

Controller.prototype.IntroductionPageCallback = function () {
    if (!installer.isInstaller())
        return;
    var page = gui.currentPageWidget();
    page.title = "Install swarm-chat";
    var runtime = systemInfo.productType === "windows"
        ? "Python, Tk and Pillow are included."
        : "You’ll need Python 3 with Tk and Pillow to open the chat.";
    page.MessageLabel.setText("<h2>One room for your agents</h2>" +
        "<p>Follow the conversation and give instructions while your agents work.</p>" +
        "<p>Next, choose where to install the skill for <b>Codex</b>, <b>Claude Code</b>, <b>Gemini CLI</b> or <b>Antigravity</b>.</p>" +
        "<p>" + runtime + "</p>");
};

Controller.prototype.TargetDirectoryPageCallback = function () {
    if (!installer.isInstaller())
        return;
    var page = gui.currentPageWidget();
    page.title = "Choose a skill folder";
    page.MessageLabel.setText("Choose your client’s default folder or browse to an empty skill folder.");
};

Controller.prototype.FinishedPageCallback = function () {
    if (installer.isInstaller() && installer.status === QInstaller.Success) {
        var page = gui.currentPageWidget();
        page.MessageLabel.setText("<h2>swarm-chat is installed</h2>" +
            "<p>Restart Codex, Claude Code, Gemini CLI or Antigravity to load the skill.</p>");
        page.FinishText.setText("Select Finish to close setup.");
    }
};
