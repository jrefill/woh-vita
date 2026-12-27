using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Threading.Tasks;
using System.Windows.Forms;

// The window of both patchers. What differs is in YoYo.cs and Butterscotch.cs; each program is compiled with one of them.
namespace WohPatcherGui
{
    internal sealed class Mode
    {
        public string Name, Argument, OutputName, Badge, Button, Complete, Message;
    }

    internal sealed class Phase
    {
        public readonly string Line, Text;
        public readonly int Percent;
        public Phase(string line, int percent, string text) { Line = line; Percent = percent; Text = text; }
    }

    internal static class Program
    {
        [STAThread]
        private static void Main()
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new MainForm());
        }
    }

    internal sealed class MainForm : Form
    {
        private static readonly Color Background = Color.FromArgb(15, 15, 17);
        private static readonly Color Surface = Color.FromArgb(27, 27, 31);
        private static readonly Color SurfaceRaised = Color.FromArgb(38, 38, 43);
        private static readonly Color Foreground = Color.FromArgb(232, 226, 211);
        private static readonly Color Muted = Color.FromArgb(155, 151, 143);
        private static readonly Color Accent = Color.FromArgb(194, 52, 72);
        private static readonly Color Good = Color.FromArgb(92, 181, 133);

        private readonly TextBox wohPath = MakePathBox();
        private readonly TextBox secondPath = MakePathBox();
        private readonly TextBox outputPath = MakePathBox();
        private readonly ComboBox modeBox = new ComboBox();
        private readonly CheckBox savesBox = new CheckBox();
        private readonly Label badge = new Label();
        private readonly Label status = new Label();
        private readonly ProgressBar progress = new ProgressBar();
        private readonly RichTextBox log = new RichTextBox();
        private readonly Button buildButton = new Button();
        private readonly Button cancelButton = new Button();
        private readonly Button revealButton = new Button();
        private Process buildProcess;
        private string lastError = "";

        public MainForm()
        {
            Text = Flavor.Title;
            ClientSize = new Size(820, 748);
            MinimumSize = new Size(760, 708);
            StartPosition = FormStartPosition.CenterScreen;
            BackColor = Background;
            ForeColor = Foreground;
            Font = new Font("Segoe UI", 9F, FontStyle.Regular, GraphicsUnit.Point);

            Controls.Add(BuildContent());
            Controls.Add(BuildHeader());
            FormClosing += OnFormClosing;
        }

        private Control BuildHeader()
        {
            Panel header = new Panel();
            header.Dock = DockStyle.Top;
            header.Height = 100;
            header.BackColor = Color.Black;

            Panel stripe = new Panel();
            stripe.Dock = DockStyle.Left;
            stripe.Width = 7;
            stripe.BackColor = Accent;
            header.Controls.Add(stripe);

            Label title = new Label();
            title.AutoSize = true;
            title.Location = new Point(28, 18);
            title.Font = new Font("Consolas", 25F, FontStyle.Bold, GraphicsUnit.Point);
            title.ForeColor = Foreground;
            title.Text = "WORLD OF HORROR";
            header.Controls.Add(title);

            Label subtitle = new Label();
            subtitle.AutoSize = true;
            subtitle.Location = new Point(31, 64);
            subtitle.ForeColor = Muted;
            subtitle.Text = Flavor.Subtitle;
            header.Controls.Add(subtitle);

            badge.Anchor = AnchorStyles.Top | AnchorStyles.Right;
            badge.AutoSize = false;
            badge.Size = new Size(132, 30);
            badge.Location = new Point(ClientSize.Width - 160, 34);
            badge.BackColor = Accent;
            badge.ForeColor = Color.White;
            badge.Font = new Font("Segoe UI", 9F, FontStyle.Bold);
            badge.TextAlign = ContentAlignment.MiddleCenter;
            badge.Text = Current.Badge;
            header.Controls.Add(badge);
            header.Resize += delegate { badge.Left = header.ClientSize.Width - 160; };

            return header;
        }

        private Control BuildContent()
        {
            Panel content = new Panel();
            content.Dock = DockStyle.Fill;
            content.Padding = new Padding(24, 18, 24, 20);

            TableLayoutPanel layout = new TableLayoutPanel();
            layout.Dock = DockStyle.Fill;
            layout.ColumnCount = 1;
            layout.RowCount = 8;
            layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100F));
            layout.RowStyles.Add(new RowStyle(SizeType.Absolute, 76F));
            layout.RowStyles.Add(new RowStyle(SizeType.Absolute, Flavor.HasSecond ? 76F : 0F));
            layout.RowStyles.Add(new RowStyle(SizeType.Absolute, 88F));
            layout.RowStyles.Add(new RowStyle(SizeType.Absolute, 76F));
            layout.RowStyles.Add(new RowStyle(SizeType.Absolute, 55F));
            layout.RowStyles.Add(new RowStyle(SizeType.Absolute, 34F));
            layout.RowStyles.Add(new RowStyle(SizeType.Percent, 100F));
            layout.RowStyles.Add(new RowStyle(SizeType.Absolute, 54F));

            layout.Controls.Add(BuildPathRow(
                Flavor.GameHeading, "Select data.win or the original ZIP", wohPath,
                BrowseWoh), 0, 0);
            if (Flavor.HasSecond) layout.Controls.Add(BuildPathRow(
                Flavor.SecondHeading, Flavor.SecondHint, secondPath,
                BrowseSecond), 0, 1);
            layout.Controls.Add(BuildModeRow(), 0, 2);
            layout.Controls.Add(BuildPathRow(
                "OUTPUT", "Where to save the finished build", outputPath,
                BrowseOutput), 0, 3);
            layout.Controls.Add(BuildStatusPanel(), 0, 4);

            progress.Dock = DockStyle.Fill;
            progress.Margin = new Padding(0, 8, 0, 6);
            progress.Minimum = 0;
            progress.Maximum = 100;
            progress.Style = ProgressBarStyle.Continuous;
            layout.Controls.Add(progress, 0, 5);

            log.Dock = DockStyle.Fill;
            log.Margin = new Padding(0, 6, 0, 8);
            log.BackColor = Color.FromArgb(8, 8, 10);
            log.ForeColor = Color.FromArgb(196, 201, 194);
            log.BorderStyle = BorderStyle.FixedSingle;
            log.Font = new Font("Consolas", 8.5F);
            log.ReadOnly = true;
            log.DetectUrls = false;
            log.Text = Flavor.Ready + "\n";
            layout.Controls.Add(log, 0, 6);
            layout.Controls.Add(BuildButtons(), 0, 7);

            content.Controls.Add(layout);
            return content;
        }

        private Mode Current { get { return Flavor.Modes[Math.Max(0, modeBox.SelectedIndex)]; } }

        private bool IsFolder { get { return Current.Argument == "--mode data"; } }

        private static bool Exists(string path) { return File.Exists(path) || Directory.Exists(path); }

        private string DefaultOutputName { get { return Current.OutputName; } }

        private Control BuildModeRow()
        {
            Panel panel = new Panel();
            panel.Dock = DockStyle.Fill;
            panel.Margin = new Padding(0, 0, 0, 8);
            panel.BackColor = Surface;

            Label label = new Label();
            label.AutoSize = true;
            label.Location = new Point(14, 17);
            label.Font = new Font("Segoe UI", 8.5F, FontStyle.Bold);
            label.ForeColor = Foreground;
            label.Text = "BUILD TYPE";
            panel.Controls.Add(label);

            modeBox.DropDownStyle = ComboBoxStyle.DropDownList;
            modeBox.FlatStyle = FlatStyle.Flat;
            modeBox.BackColor = Color.FromArgb(12, 12, 14);
            modeBox.ForeColor = Foreground;
            modeBox.Location = new Point(250, 13);
            modeBox.Width = 420;
            foreach (Mode mode in Flavor.Modes) modeBox.Items.Add(mode.Name);
            modeBox.SelectedIndex = 0;
            modeBox.SelectedIndexChanged += delegate
            {
                badge.Text = Current.Badge;
                buildButton.Text = Current.Button;
                if (!String.IsNullOrWhiteSpace(outputPath.Text))
                    outputPath.Text = Path.Combine(
                        Path.GetDirectoryName(outputPath.Text), DefaultOutputName);
            };
            panel.Controls.Add(modeBox);

            savesBox.Text = "Also output my save from the PC game";
            savesBox.AutoSize = true;
            savesBox.Location = new Point(250, 47);
            savesBox.ForeColor = Foreground;
            panel.Controls.Add(savesBox);
            return panel;
        }

        private Control BuildPathRow(
            string heading, string hint, TextBox box, EventHandler browseHandler)
        {
            Panel panel = new Panel();
            panel.Dock = DockStyle.Fill;
            panel.Margin = new Padding(0, 0, 0, 8);
            panel.BackColor = Surface;

            Label label = new Label();
            label.AutoSize = true;
            label.Location = new Point(14, 9);
            label.Font = new Font("Segoe UI", 8.5F, FontStyle.Bold);
            label.ForeColor = Foreground;
            label.Text = heading;
            panel.Controls.Add(label);

            Label hintLabel = new Label();
            hintLabel.AutoSize = true;
            hintLabel.Location = new Point(14, 29);
            hintLabel.ForeColor = Muted;
            hintLabel.Font = new Font("Segoe UI", 8F);
            hintLabel.Text = hint;
            panel.Controls.Add(hintLabel);

            box.Location = new Point(250, 18);
            box.Anchor = AnchorStyles.Left | AnchorStyles.Right | AnchorStyles.Top;
            box.Width = panel.Width - 354;
            panel.Controls.Add(box);

            Button browse = MakeButton("BROWSE", SurfaceRaised, Foreground);
            browse.Size = new Size(90, 32);
            browse.Location = new Point(panel.Width - 100, 17);
            browse.Anchor = AnchorStyles.Top | AnchorStyles.Right;
            browse.Click += browseHandler;
            panel.Controls.Add(browse);

            panel.Resize += delegate { box.Width = Math.Max(120, panel.ClientSize.Width - 364); };
            return panel;
        }

        private Control BuildStatusPanel()
        {
            Panel panel = new Panel();
            panel.Dock = DockStyle.Fill;
            panel.Margin = new Padding(0, 2, 0, 0);
            panel.BackColor = SurfaceRaised;

            status.Dock = DockStyle.Fill;
            status.Padding = new Padding(14, 0, 14, 0);
            status.TextAlign = ContentAlignment.MiddleLeft;
            status.Font = new Font("Segoe UI", 9F, FontStyle.Bold);
            status.ForeColor = Muted;
            status.Text = "READY — exact versions will be verified before patching";
            panel.Controls.Add(status);
            return panel;
        }

        private Control BuildButtons()
        {
            FlowLayoutPanel buttons = new FlowLayoutPanel();
            buttons.Dock = DockStyle.Fill;
            buttons.FlowDirection = FlowDirection.RightToLeft;
            buttons.WrapContents = false;
            buttons.Padding = new Padding(0, 6, 0, 0);

            buildButton.Text = Current.Button;
            buildButton.Size = new Size(178, 38);
            StyleButton(buildButton, Accent, Color.White);
            buildButton.Click += StartBuild;

            cancelButton.Text = "CANCEL";
            cancelButton.Size = new Size(112, 38);
            StyleButton(cancelButton, SurfaceRaised, Foreground);
            cancelButton.Enabled = false;
            cancelButton.Click += CancelBuild;

            revealButton.Text = "SHOW OUTPUT";
            revealButton.Size = new Size(148, 38);
            StyleButton(revealButton, SurfaceRaised, Foreground);
            revealButton.Enabled = false;
            revealButton.Click += RevealOutput;

            buttons.Controls.Add(buildButton);
            buttons.Controls.Add(cancelButton);
            buttons.Controls.Add(revealButton);
            return buttons;
        }

        private static TextBox MakePathBox()
        {
            TextBox box = new TextBox();
            box.Height = 30;
            box.BackColor = Color.FromArgb(12, 12, 14);
            box.ForeColor = Foreground;
            box.BorderStyle = BorderStyle.FixedSingle;
            box.Font = new Font("Segoe UI", 9F);
            return box;
        }

        private static Button MakeButton(string text, Color back, Color fore)
        {
            Button button = new Button();
            button.Text = text;
            StyleButton(button, back, fore);
            return button;
        }

        private static void StyleButton(Button button, Color back, Color fore)
        {
            button.FlatStyle = FlatStyle.Flat;
            button.FlatAppearance.BorderSize = 0;
            button.BackColor = back;
            button.ForeColor = fore;
            button.Font = new Font("Segoe UI", 8.5F, FontStyle.Bold);
            button.Cursor = Cursors.Hand;
        }

        private void BrowseWoh(object sender, EventArgs e)
        {
            using (OpenFileDialog dialog = new OpenFileDialog())
            {
                dialog.Title = "Select " + Flavor.GameName + " data.win or ZIP";
                dialog.Filter = "World of Horror (data.win;*.zip)|data.win;*.zip|All files (*.*)|*.*";
                dialog.CheckFileExists = true;
                if (dialog.ShowDialog(this) == DialogResult.OK)
                {
                    wohPath.Text = dialog.FileName;
                    if (String.IsNullOrWhiteSpace(outputPath.Text))
                    {
                        outputPath.Text = Path.Combine(
                            Path.GetDirectoryName(dialog.FileName), DefaultOutputName);
                    }
                }
            }
        }

        private void BrowseSecond(object sender, EventArgs e)
        {
            using (OpenFileDialog dialog = new OpenFileDialog())
            {
                dialog.Title = Flavor.SecondTitle;
                dialog.Filter = Flavor.SecondFilter;
                dialog.CheckFileExists = true;
                if (dialog.ShowDialog(this) == DialogResult.OK)
                    secondPath.Text = dialog.FileName;
            }
        }

        private void BrowseOutput(object sender, EventArgs e)
        {
            if (IsFolder)
            {
                using (FolderBrowserDialog dialog = new FolderBrowserDialog())
                {
                    dialog.Description = "Where should the folder " + DefaultOutputName + " be made?";
                    if (!String.IsNullOrWhiteSpace(outputPath.Text))
                        dialog.SelectedPath = Path.GetDirectoryName(outputPath.Text);
                    if (dialog.ShowDialog(this) == DialogResult.OK)
                        outputPath.Text = Path.Combine(dialog.SelectedPath, DefaultOutputName);
                }
                return;
            }
            using (SaveFileDialog dialog = new SaveFileDialog())
            {
                string type = Path.GetExtension(Current.OutputName).Substring(1);
                dialog.Title = type == "vpk" ? "Save PS Vita VPK" : "Save patched Android application";
                dialog.Filter = type == "vpk" ? "PS Vita package (*.vpk)|*.vpk" : "Android APK (*.apk)|*.apk";
                dialog.DefaultExt = type;
                dialog.AddExtension = true;
                dialog.OverwritePrompt = true;
                dialog.FileName = String.IsNullOrWhiteSpace(outputPath.Text)
                    ? DefaultOutputName
                    : Path.GetFileName(outputPath.Text);
                if (!String.IsNullOrWhiteSpace(outputPath.Text))
                    dialog.InitialDirectory = Path.GetDirectoryName(outputPath.Text);
                if (dialog.ShowDialog(this) == DialogResult.OK)
                    outputPath.Text = dialog.FileName;
            }
        }

        private async void StartBuild(object sender, EventArgs e)
        {
            if (!ValidateInputs())
                return;

            string cli = Path.Combine(Application.StartupPath, Flavor.Cli);
            if (!File.Exists(cli))
            {
                ShowError("The patcher CLI is missing. Extract the complete ZIP before running it.");
                return;
            }

            SetBusy(true);
            progress.Value = 3;
            status.ForeColor = Foreground;
            status.Text = "STARTING PATCHER";
            log.Clear();
            AppendLog("WORLD OF HORROR build started: " + modeBox.Text);
            AppendLog("Input files are read-only; work is performed in a temporary folder.");

            ProcessStartInfo info = new ProcessStartInfo();
            info.FileName = cli;
            info.Arguments = Current.Argument + " --woh " + Quote(wohPath.Text.Trim())
                + (Flavor.HasSecond ? Flavor.SecondOption + Quote(secondPath.Text.Trim()) : "")
                + (savesBox.Checked ? " --saves" : "")
                + " --output " + Quote(outputPath.Text.Trim());
            info.UseShellExecute = false;
            info.CreateNoWindow = true;
            info.RedirectStandardOutput = true;
            info.RedirectStandardError = true;
            info.EnvironmentVariables["PYTHONUNBUFFERED"] = "1";

            buildProcess = new Process();
            buildProcess.StartInfo = info;
            buildProcess.OutputDataReceived += delegate(object o, DataReceivedEventArgs args)
            {
                if (args.Data != null) HandleBuildLine(args.Data, false);
            };
            buildProcess.ErrorDataReceived += delegate(object o, DataReceivedEventArgs args)
            {
                if (args.Data != null) HandleBuildLine(args.Data, true);
            };

            int exitCode = -1;
            try
            {
                buildProcess.Start();
                buildProcess.BeginOutputReadLine();
                buildProcess.BeginErrorReadLine();
                await Task.Run(delegate { buildProcess.WaitForExit(); });
                exitCode = buildProcess.ExitCode;
            }
            catch (Exception ex)
            {
                lastError = ex.Message;
                AppendLog("ERROR: " + ex.Message);
            }
            finally
            {
                if (buildProcess != null)
                {
                    buildProcess.Dispose();
                    buildProcess = null;
                }
            }

            SetBusy(false);
            if (exitCode == 0 && Exists(outputPath.Text.Trim()))
            {
                progress.Value = 100;
                status.ForeColor = Good;
                status.Text = Current.Complete;
                revealButton.Enabled = true;
                MessageBox.Show(
                    this,
                    Current.Message + (savesBox.Checked
                        ? "\n\nYour save is in the -saves folder beside it. INSTALL.txt in there says where to copy it."
                        : ""),
                    "Patch complete",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Information);
            }
            else
            {
                progress.Value = 0;
                status.ForeColor = Accent;
                status.Text = "FAILED — REVIEW THE LOG";
                ShowError(String.IsNullOrWhiteSpace(lastError)
                    ? "The patcher did not finish successfully. Review the log for details."
                    : lastError);
            }
        }

        private bool ValidateInputs()
        {
            if (!File.Exists(wohPath.Text.Trim()))
            {
                ShowError("Select the data.win or ZIP archive of " + Flavor.GameName + ".");
                return false;
            }
            if (Flavor.HasSecond && !File.Exists(secondPath.Text.Trim()))
            {
                ShowError(Flavor.SecondTitle + ".");
                return false;
            }
            if (String.IsNullOrWhiteSpace(outputPath.Text))
            {
                ShowError("Choose where the build should be saved.");
                return false;
            }
            string outputDirectory = Path.GetDirectoryName(Path.GetFullPath(outputPath.Text.Trim()));
            if (!Directory.Exists(outputDirectory))
            {
                ShowError("The output folder does not exist.");
                return false;
            }
            return true;
        }

        private void HandleBuildLine(string line, bool isError)
        {
            if (IsDisposed) return;
            BeginInvoke((MethodInvoker)delegate
            {
                AppendLog(line);
                if (isError && line.StartsWith("ERROR:", StringComparison.OrdinalIgnoreCase))
                    lastError = line.Substring(6).Trim();
                UpdateProgress(line);
            });
        }

        private void UpdateProgress(string line)
        {
            int value = progress.Value;
            string text = null;
            foreach (Phase phase in Flavor.Phases)
            {
                if (line.IndexOf(phase.Line, StringComparison.OrdinalIgnoreCase) < 0) continue;
                value = phase.Percent;
                text = phase.Text;
                break;
            }
            if (value != progress.Value) progress.Value = value;
            if (text != null) status.Text = text;
        }

        private void AppendLog(string line)
        {
            log.AppendText(line + Environment.NewLine);
            log.SelectionStart = log.TextLength;
            log.ScrollToCaret();
        }

        private void SetBusy(bool busy)
        {
            modeBox.Enabled = !busy;
            savesBox.Enabled = !busy;
            wohPath.Enabled = !busy;
            secondPath.Enabled = !busy;
            outputPath.Enabled = !busy;
            buildButton.Enabled = !busy;
            cancelButton.Enabled = busy;
            revealButton.Enabled = !busy && Exists(outputPath.Text.Trim());
            UseWaitCursor = busy;
            lastError = "";
        }

        private void CancelBuild(object sender, EventArgs e)
        {
            if (buildProcess == null) return;
            if (MessageBox.Show(
                this, "Stop the current build?", "Cancel build",
                MessageBoxButtons.YesNo, MessageBoxIcon.Warning) != DialogResult.Yes)
                return;
            StopBuild();
            AppendLog("Build cancelled by user.");
        }

        private void StopBuild()
        {
            // The patcher starts other programs, which would keep running if only it was stopped.
            try
            {
                ProcessStartInfo info = new ProcessStartInfo("taskkill", "/PID " + buildProcess.Id + " /T /F");
                info.UseShellExecute = false;
                info.CreateNoWindow = true;
                using (Process stop = Process.Start(info)) stop.WaitForExit();
            }
            catch { }
        }

        private void RevealOutput(object sender, EventArgs e)
        {
            string output = outputPath.Text.Trim();
            if (!Exists(output)) return;
            Process.Start("explorer.exe", "/select," + Quote(output));
        }

        private void OnFormClosing(object sender, FormClosingEventArgs e)
        {
            if (buildProcess == null) return;
            if (MessageBox.Show(
                this, "A build is still running. Stop it and exit?", "Exit patcher",
                MessageBoxButtons.YesNo, MessageBoxIcon.Warning) != DialogResult.Yes)
            {
                e.Cancel = true;
                return;
            }
            StopBuild();
        }

        private void ShowError(string message)
        {
            MessageBox.Show(this, message, Flavor.Title,
                MessageBoxButtons.OK, MessageBoxIcon.Error);
        }

        private static string Quote(string value)
        {
            return "\"" + value.Replace("\"", "\\\"") + "\"";
        }
    }
}
