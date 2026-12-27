namespace WohPatcherGui
{
    internal static class Flavor
    {
        public const string Title = "WORLD OF HORROR Butterscotch Patcher";
        public const string Subtitle = "0.9.84 OR 1.2.3.X   /   PS VITA OR ANDROID   /   BUTTERSCOTCH ENGINE";
        public const string Cli = "WOH-Butterscotch-Patcher-CLI.exe";
        public const string GameName = "World of Horror 0.9.84 or 1.2.3.X";
        public const string GameHeading = "WORLD OF HORROR 0.9.84 / 1.2.3.X";
        // No second input: the Mac program that 1.2 needs is found in the game's folder or ZIP.
        public static readonly bool HasSecond = false;
        public const string SecondHeading = "", SecondHint = "", SecondTitle = "", SecondFilter = "", SecondOption = "";
        public const string Ready = "Ready. The version is recognised by itself. For 1.2.3.X, keep wohgame.app in the "
            + "game's folder: its code is translated on this PC.";

        public static readonly Mode[] Modes =
        {
            new Mode
            {
                Name = "PS Vita: one VPK", Argument = "--mode vpk",
                OutputName = "WorldOfHorror-Butterscotch.vpk",
                Badge = "PS VITA VPK", Button = "BUILD VPK", Complete = "COMPLETE — VPK BUILT",
                Message = "The PS Vita VPK was built. Install it with VitaShell."
            },
            new Mode
            {
                Name = "PS Vita: small VPK + data folder", Argument = "--mode vpk-data",
                OutputName = "WorldOfHorror-Butterscotch-small.vpk",
                Badge = "PS VITA VPK", Button = "BUILD VPK", Complete = "COMPLETE — VPK AND DATA BUILT",
                Message = "Copy the folder inside the -data folder beside the VPK to ux0:data/ on the Vita, then install "
                    + "the VPK. INSTALL.txt in the -data folder has the exact names."
            },
            new Mode
            {
                Name = "PS Vita: data folder only (the small VPK is installed)", Argument = "--mode data",
                OutputName = "WorldOfHorror-Butterscotch-data",
                Badge = "PS VITA DATA", Button = "BUILD DATA", Complete = "COMPLETE — DATA FOLDER BUILT",
                Message = "Copy the wohbs or wohbs12 folder inside the new folder to ux0:data/ on the Vita."
            },
            new Mode
            {
                Name = "Android: signed APK", Argument = "--mode apk",
                OutputName = "WorldOfHorror-Butterscotch-Android.apk",
                Badge = "SIGNED APK", Button = "BUILD SIGNED APK", Complete = "COMPLETE — SIGNED APK VERIFIED",
                Message = "The Android APK was built, signed and verified successfully."
            }
        };

        public static readonly Phase[] Phases =
        {
            new Phase("Inputs verified", 5, "GAME VERSION VERIFIED"),
            new Phase("Translating the 1.2 game code", 8, "TRANSLATING THE 1.2 GAME CODE — THIS TAKES A MINUTE OR MORE"),
            new Phase("Changing the game code", 50, "CHANGING THE GAME CODE AND CONVERTING TEXTURES"),
            new Phase("Converting music", 80, "CONVERTING MUSIC"),
            new Phase("Writing the VPK", 94, "WRITING THE VPK"),
            new Phase("Writing the APK", 90, "WRITING THE APK"),
            new Phase("Writing the data folder", 94, "WRITING THE DATA FOLDER"),
            new Phase("Verifying APK signature", 98, "VERIFYING APK SIGNATURE"),
            new Phase("Signing APK", 95, "SIGNING APK"),
            new Phase("Created ", 100, "FINALIZING")
        };
    }
}
