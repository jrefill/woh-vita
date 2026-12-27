namespace WohPatcherGui
{
    internal static class Flavor
    {
        public const string Title = "WORLD OF HORROR YoYo Patcher";
        public const string Subtitle = "0.9.84  +  LOOP CAT 1.1.2   /   PS VITA";
        public const string Cli = "WOH-YoYo-Patcher-CLI.exe";
        public const string GameName = "World of Horror 0.9.84";
        public const string GameHeading = "WORLD OF HORROR 0.9.84";
        public const string SecondHeading = "LOOP CAT 1.1.2";
        public const string SecondHint = "Select the unmodified donor APK";
        public const string SecondTitle = "Select the Loop Cat 1.1.2 APK";
        public const string SecondFilter = "Android APK (*.apk)|*.apk|All files (*.*)|*.*";
        public const string SecondOption = " --loop-cat ";
        public static readonly bool HasSecond = true;
        public const string Ready = "Ready. Select both original games and an output location.";

        public static readonly Mode[] Modes =
        {
            new Mode
            {
                Name = "PS Vita: one VPK", Argument = "--mode vpk",
                OutputName = "WorldOfHorror-0.9.84-Vita.vpk",
                Badge = "PS VITA VPK", Button = "BUILD VPK", Complete = "COMPLETE — VPK BUILT",
                Message = "The PS Vita VPK was built. Install it with VitaShell."
            },
            new Mode
            {
                Name = "PS Vita: small VPK + data folder", Argument = "--mode vpk-data",
                OutputName = "WorldOfHorror-0.9.84-Vita-small.vpk",
                Badge = "PS VITA VPK", Button = "BUILD VPK", Complete = "COMPLETE — VPK BUILT",
                Message = "Install the VPK, then copy the woh folder from the -data folder beside it to ux0:data/ on the Vita."
            },
            new Mode
            {
                Name = "PS Vita: data folder only (the small VPK is installed)", Argument = "--mode data",
                OutputName = "WorldOfHorror-0.9.84-Vita-data",
                Badge = "PS VITA DATA", Button = "BUILD DATA", Complete = "COMPLETE — DATA FOLDER BUILT",
                Message = "Copy the woh folder inside the new folder to ux0:data/ on the Vita."
            }
        };

        public static readonly Phase[] Phases =
        {
            new Phase("Inputs verified", 12, "INPUT VERSIONS VERIFIED"),
            new Phase("Applying game compatibility fixes", 25, "APPLYING GAME COMPATIBILITY FIXES"),
            new Phase("Preparing Vita game data", 25, "PREPARING VITA GAME DATA AND TEXTURES"),
            new Phase("Building Vita game package", 56, "BUILDING VITA GAME PACKAGE"),
            new Phase("Patching YoYo Loader", 80, "PATCHING YOYO LOADER"),
            new Phase("Packaging VPK", 91, "PACKAGING VPK"),
            new Phase("Writing the data folder", 91, "WRITING THE DATA FOLDER"),
            new Phase("Created ", 100, "FINALIZING")
        };
    }
}
