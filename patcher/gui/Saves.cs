// Moves World of Horror saves between Windows, PS Vita and Android. Without arguments it opens a window.
//   WOH-Saves.exe --to vita|vita-yoyo|android|pc --output FOLDER [--from save.ito] [--version 0.9.84|1.2] [--no-achievements]
// The save is the same INI file (save.ito) everywhere. It never changes the file it reads.
using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Reflection;
using System.Text;
using System.Windows.Forms;

[assembly: AssemblyTitle("WORLD OF HORROR Saves")]

namespace WohSaves
{
    internal sealed class Save
    {
        // One byte is one character, so text in any language comes out exactly as it went in.
        private static readonly Encoding Bytes = Encoding.GetEncoding(28591);
        // These describe the screen and controls of one device. Without them the game uses its defaults.
        private static readonly HashSet<string> DeviceOptions = new HashSet<string>
            { "ful", "fps", "scale", "crt", "filter", "border", "stretch", "controller" };

        private readonly List<string> lines = new List<string>();
        public string Version;
        public int Achievements;
        public string Story;

        public static string PcFile
        {
            get
            {
                return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "wohgame", "save.ito");
            }
        }

        private static bool Split(string line, out string key, out string value)
        {
            int equals = line.IndexOf('=');
            key = equals < 0 ? "" : line.Substring(0, equals).Trim();
            value = equals < 0 ? "" : line.Substring(equals + 1).Trim().Trim('"');
            return equals > 0;
        }

        private static bool Earned(string value)
        {
            int number;
            return value == "yes" || (value.Length == 4 && Int32.TryParse(value, out number));
        }

        public static Save Read(string path)
        {
            if (!File.Exists(path)) throw new IOException("There is no save at " + path);
            if (new FileInfo(path).Length > 4 * 1024 * 1024) throw new IOException("This is not a World of Horror save: " + path);
            Save save = new Save();
            string text = Bytes.GetString(File.ReadAllBytes(path));
            if (text.StartsWith("\u00EF\u00BB\u00BF")) text = text.Substring(3);
            string section = "", name = "", doom = "";
            bool events = false, newer = false, story = false;
            foreach (string raw in text.Replace("\r\n", "\n").Split('\n'))
            {
                string line = raw.TrimEnd('\r'), key, value;
                save.lines.Add(line);
                if (line.TrimStart().StartsWith("[")) { section = line.Trim().Trim('[', ']'); continue; }
                if (!Split(line, out key, out value)) continue;
                if (section == "events") { events = true; if (key == "250") newer = true; }
                if (section == "achievement" && Earned(value)) save.Achievements++;
                if (section != "town") continue;
                double number;
                if (key == "status") story = Double.TryParse(value, System.Globalization.NumberStyles.Float,
                    System.Globalization.CultureInfo.InvariantCulture, out number) && number > 0;
                if (key == "character[0,3]") name = Encoding.UTF8.GetString(Bytes.GetBytes(value));
                if (key == "doom[0,0]") doom = value.Split('.')[0];
            }
            if (!events) throw new IOException("This is not a World of Horror save with progress in it: " + path);
            save.Version = newer ? "1.2" : "0.9.84"; // 1.2 has 250 events, 0.9.84 has 160
            save.Story = story ? name + ", DOOM " + doom + "%" : null;
            return save;
        }

        public string Summary
        {
            get
            {
                return "World of Horror " + Version + ", " + Achievements + " achievement" + (Achievements == 1 ? "" : "s")
                    + ", " + (Story == null ? "no unfinished story" : "unfinished story: " + Story);
            }
        }

        public void Write(string path, string newline, bool achievements)
        {
            StringBuilder text = new StringBuilder();
            string section = "";
            foreach (string line in lines)
            {
                string key, value, result = line;
                if (line.TrimStart().StartsWith("[")) section = line.Trim().Trim('[', ']');
                else if (Split(line, out key, out value))
                {
                    if (section == "options" && DeviceOptions.Contains(key)) continue;
                    if (section == "achievement" && !achievements && Earned(value)) result = key + "=\"\"";
                }
                text.Append(result).Append(newline);
            }
            Directory.CreateDirectory(Path.GetDirectoryName(path));
            File.WriteAllBytes(path, Bytes.GetBytes(text.ToString().TrimEnd('\r', '\n') + newline));
        }
    }

    internal sealed class Target
    {
        public string Id, Name;
        public override string ToString() { return Name; }

        public static readonly Target[] All =
        {
            new Target { Id = "vita", Name = "PS Vita (Butterscotch)" },
            new Target { Id = "vita-yoyo", Name = "PS Vita (YoYo, 0.9.84 only)" },
            new Target { Id = "android", Name = "Android" },
            new Target { Id = "pc", Name = "Windows PC" }
        };

        /// Where the save goes, below the folder that INSTALL.txt says to copy to.
        private string Place(string version)
        {
            if (Id == "vita") return (version == "1.2" ? "wohbs12" : "wohbs") + "/save/save.ito";
            if (Id == "android") return (version == "1.2" ? "com.horror.wohbs1200" : "com.horror.wohbs0984") + "/files/save/save.ito";
            if (Id == "pc") return "wohgame/save.ito";
            if (version != "0.9.84") throw new IOException("The YoYo version is 0.9.84, but this save is from " + version + ".");
            return "gms/WOHYY0984/assets/save.ito";
        }

        private string Instructions(string version, bool trophies)
        {
            string place = Place(version), folder = place.Substring(0, place.IndexOf('/')), text;
            if (Id == "android")
                text = "1. Start the app once, then close it completely.\n2. Copy the " + folder + " folder into Android/data/ on the device's storage.\n"
                    + "   Many devices only allow that from a PC. With USB debugging on:\n"
                    + "   adb push " + place + " /sdcard/Android/data/" + place + "\n";
            else if (Id == "pc")
                text = "1. Close the game.\n2. Copy the " + folder + " folder into %LOCALAPPDATA% (paste that in Explorer's address bar).\n"
                    + "Steam Cloud may offer an older save at the next start: keep the local one.\n"
                    + "The Steam game may give you the achievements that are in the save.\n";
            else
                text = "1. Start the app once, then close it.\n2. Copy the " + folder + " folder to ux0:data/, giving ux0:data/" + place + "\n";
            if (trophies && Id.StartsWith("vita"))
                text += "\nWith NoTrpDrm, the achievements in this save unlock their trophies as soon as the game starts. That cannot be undone.\n";
            return "WORLD OF HORROR " + version + " save for " + Name + "\n\n" + text
                + "\nThis replaces the save that is there. Make a copy of that one first if you want to keep it.\n"
                + "An unfinished story made with mods needs the same mods.\nScreen settings are not carried over.\n";
        }

        /// Returns the file it made.
        public string Convert(Save save, string output, bool achievements)
        {
            string file = Path.Combine(output, Place(save.Version).Replace('/', Path.DirectorySeparatorChar));
            string note = Path.Combine(output, "INSTALL.txt");
            // INSTALL.txt marks a folder made by this program. Anything else could be somebody's only save.
            if (File.Exists(file) && !File.Exists(note))
                throw new IOException("There is already a save at " + file + ". Choose another output folder.");
            save.Write(file, Id == "pc" ? "\r\n" : "\n", achievements);
            File.WriteAllText(note, Instructions(save.Version, achievements && save.Achievements > 0).Replace("\n", "\r\n"));
            return file;
        }
    }

    internal static class Program
    {
        [STAThread]
        private static int Main(string[] args)
        {
            if (args.Length > 0) return Run(args);
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new Window());
            return 0;
        }

        private static int Run(string[] args)
        {
            try
            {
                string from = Save.PcFile, to = null, output = null, version = null;
                bool achievements = true;
                for (int i = 0; i < args.Length; i++)
                {
                    string name = args[i];
                    if (name == "--no-achievements") { achievements = false; continue; }
                    if (i + 1 == args.Length) throw new IOException("Unknown or incomplete option: " + name);
                    string value = args[++i];
                    if (name == "--from") from = value;
                    else if (name == "--to") to = value;
                    else if (name == "--output") output = value;
                    else if (name == "--version") version = value;
                    else throw new IOException("Unknown option: " + name);
                }
                Target target = Array.Find(Target.All, delegate(Target t) { return t.Id == to; });
                if (target == null || output == null) throw new IOException("--to vita|vita-yoyo|android|pc and --output FOLDER are needed.");
                Save save = Save.Read(from);
                if (version != null && version != save.Version)
                    throw new IOException("The save is from World of Horror " + save.Version + ", but this is " + version + ". Saves only work in their own version.");
                string made = target.Convert(save, Path.GetFullPath(output), achievements);
                Console.WriteLine("Save: " + save.Summary);
                Console.WriteLine("Created save " + made);
                return 0;
            }
            catch (Exception ex)
            {
                Console.Error.WriteLine(ex.Message);
                return 1;
            }
        }
    }

    internal sealed class Window : Form
    {
        private static readonly Color Ink = Color.FromArgb(231, 226, 210), Muted = Color.FromArgb(150, 150, 150), Accent = Color.FromArgb(197, 48, 70);
        private readonly TextBox from = Box(), output = Box();
        private readonly ComboBox to = new ComboBox();
        private readonly CheckBox achievements = new CheckBox();
        private readonly Label status = new Label();

        public Window()
        {
            Text = "WORLD OF HORROR Saves";
            Font = new Font("Segoe UI", 9F);
            BackColor = Color.FromArgb(14, 14, 16);
            ForeColor = Ink;
            AutoScaleMode = AutoScaleMode.Dpi;
            ClientSize = new Size(660, 336);
            FormBorderStyle = FormBorderStyle.FixedSingle;
            MaximizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;

            Row("SAVE", 24, from, PickSave);
            Caption("FOR", 68);
            to.DropDownStyle = ComboBoxStyle.DropDownList;
            to.FlatStyle = FlatStyle.Flat;
            to.BackColor = Color.FromArgb(12, 12, 14);
            to.ForeColor = Ink;
            to.SetBounds(110, 64, 430, 26);
            to.Items.AddRange(Target.All);
            to.SelectedIndex = 0;
            Controls.Add(to);
            achievements.Text = "Keep achievements (on the Vita this unlocks their trophies for good)";
            achievements.Checked = true;
            achievements.SetBounds(110, 98, 520, 24);
            Controls.Add(achievements);
            Row("OUTPUT", 136, output, PickOutput);

            status.SetBounds(20, 178, 620, 84);
            status.ForeColor = Muted;
            Controls.Add(status);
            Button make = MakeButton("MAKE SAVE FOLDER", Accent, 460, 280, 180);
            make.Click += Make;

            from.TextChanged += delegate { ShowSave(); };
            output.Text = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "WorldOfHorror-saves");
            if (File.Exists(Save.PcFile)) from.Text = Save.PcFile;
            else status.Text = "No save of the PC game was found. Select a save.ito, for example one copied from the Vita.";
        }

        private static TextBox Box()
        {
            TextBox box = new TextBox();
            box.BackColor = Color.FromArgb(12, 12, 14);
            box.ForeColor = Ink;
            box.BorderStyle = BorderStyle.FixedSingle;
            return box;
        }

        private void Caption(string text, int y)
        {
            Label label = new Label();
            label.Text = text;
            label.AutoSize = true;
            label.Font = new Font("Segoe UI", 9F, FontStyle.Bold);
            label.Location = new Point(20, y);
            Controls.Add(label);
        }

        private Button MakeButton(string text, Color back, int x, int y, int width)
        {
            Button button = new Button();
            button.Text = text;
            button.FlatStyle = FlatStyle.Flat;
            button.FlatAppearance.BorderSize = 0;
            button.BackColor = back;
            button.ForeColor = Color.White;
            button.Font = new Font("Segoe UI", 8.5F, FontStyle.Bold);
            button.SetBounds(x, y, width, 34);
            Controls.Add(button);
            return button;
        }

        private void Row(string text, int y, TextBox box, EventHandler browse)
        {
            Caption(text, y + 4);
            box.SetBounds(110, y, 430, 26);
            Controls.Add(box);
            MakeButton("BROWSE", Color.FromArgb(38, 38, 43), 552, y - 4, 88).Click += browse;
        }

        private void ShowSave()
        {
            try { status.Text = Save.Read(from.Text.Trim()).Summary; }
            catch (Exception ex) { status.Text = ex.Message; }
        }

        private void PickSave(object sender, EventArgs e)
        {
            using (OpenFileDialog dialog = new OpenFileDialog())
            {
                dialog.Title = "Select a World of Horror save";
                dialog.Filter = "World of Horror save (save.ito)|save.ito|All files (*.*)|*.*";
                if (dialog.ShowDialog(this) == DialogResult.OK) from.Text = dialog.FileName;
            }
        }

        private void PickOutput(object sender, EventArgs e)
        {
            using (FolderBrowserDialog dialog = new FolderBrowserDialog())
            {
                dialog.Description = "Where should the folder WorldOfHorror-saves be made?";
                if (dialog.ShowDialog(this) == DialogResult.OK) output.Text = Path.Combine(dialog.SelectedPath, "WorldOfHorror-saves");
            }
        }

        private void Make(object sender, EventArgs e)
        {
            try
            {
                string folder = Path.GetFullPath(output.Text.Trim());
                string made = ((Target)to.SelectedItem).Convert(Save.Read(from.Text.Trim()), folder, achievements.Checked);
                status.Text = "Done. INSTALL.txt in the folder says where to copy it.\n" + made;
                System.Diagnostics.Process.Start("explorer.exe", "/select,\"" + Path.Combine(folder, "INSTALL.txt") + "\"");
            }
            catch (Exception ex)
            {
                MessageBox.Show(this, ex.Message, Text, MessageBoxButtons.OK, MessageBoxIcon.Error);
            }
        }
    }
}
