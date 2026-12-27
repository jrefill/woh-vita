// Gives the 1.2 data file (compiled to machine code, no bytecode) a bytecode section made of the translated functions in WOH_ASM.
using System.Linq; using System.IO; using System.Text; using System.Text.RegularExpressions; using UndertaleModLib.Compiler; using UndertaleModLib.Models; using IT = UndertaleModLib.Models.UndertaleInstruction.InstanceType;
var old = Data.FORM.Chunks.ToList(); Data.FORM.Chunks.Clear();
foreach (var kv in old) { if ((kv.Key == "FEAT" || kv.Key == "STRG") && !Data.FORM.Chunks.ContainsKey("CODE")) { Data.FORM.Chunks["CODE"] = new UndertaleChunkCODE(); Data.FORM.Chunks["VARI"] = new UndertaleChunkVARI(); Data.FORM.Chunks["FUNC"] = new UndertaleChunkFUNC(); } Data.FORM.Chunks[kv.Key] = kv.Value; }
foreach (var k in new[] { "CODE", "VARI", "FUNC" }) Data.FORM.ChunksTypeDict[Data.FORM.Chunks[k].GetType()] = Data.FORM.Chunks[k];
var files = Directory.GetFiles(Environment.GetEnvironmentVariable("WOH_ASM"), "*.asm").OrderBy(x => x).Select(f => File.ReadAllText(f).Split('\n')).ToList();
var strs = new Dictionary<string, int>(); for (int i = Data.Strings.Count - 1; i >= 0; i--) strs[Data.Strings[i].Content] = i;
int Str(string s) { if (!strs.TryGetValue(s, out int i)) { Data.Strings.Add(new UndertaleString(s)); strs[s] = i = Data.Strings.Count - 1; } return i; }
var B = Data.BuiltinList; bool Built(string n) => n == "undefined" || B.GlobalArrayVars.ContainsKey(n) || B.GlobalVars.ContainsKey(n) || B.InstanceVars.ContainsKey(n) || B.InstanceLimitedVars.ContainsKey(n);
int nextId = 0; var seen = new Dictionary<string, int>();
int Var(string n, IT t, int? id = null) { string k = t + "." + n; if (seen.TryGetValue(k, out int i)) return i; int s = Str(n); Data.Variables.Add(new UndertaleVariable { Name = Data.Strings[s], InstanceType = t, VarID = id ?? (Built(n) ? -6 : nextId++), NameStringID = s }); return seen[k] = Data.Variables.Count - 1; }
var ids = new Dictionary<string, int>(); int Id(string n) => ids.TryGetValue(n, out int i) ? i : ids[n] = nextId++;
Var("prototype", IT.Self, Id("prototype")); Var("@@array@@", IT.Self, Id("@@array@@"));
for (int q = 0; q < 16; q++) Var("argument" + q, IT.Builtin, 0);
var rx = new Regex(@"^(?:push|pushglb|pushbltn|pushloc|pushi|pop)\.\S+ (?:\[\w+\])?(-?\w+)\.([A-Za-z_]\w*)$"); var rf = new Regex(@"^call\.i (\S+?)\(|\[function\](\S+)"); var fn = new HashSet<string>();
foreach (var l in files) foreach (var x in l.Skip(2)) {
    if (x.StartsWith("push.s ")) continue;
    var m = rx.Match(x); if (m.Success && m.Groups[1].Value != "local") { string w = m.Groups[1].Value, n = m.Groups[2].Value; Var(n, w == "global" && !Built(n) ? IT.Global : IT.Self, Built(n) ? -6 : Id(n)); }
    m = rf.Match(x); if (m.Success) { string n = m.Groups[1].Success ? m.Groups[1].Value : m.Groups[2].Value; if (fn.Add(n)) Data.Functions.Add(new UndertaleFunction { Name = Data.Strings[Str(n)], NameStringID = Str(n) }); }
}
var codes = new Dictionary<string, UndertaleCode>(); var warn = new HashSet<string>(); int bad = 0;
foreach (var l in files) { var c = new UndertaleCode { Name = Data.Strings[Str(l[0])], ArgumentsCount = 0 }; codes[l[0]] = c; Data.Code.Add(c); }
foreach (var l in files) {
    var names = l[1].Substring(6).Split(' ', StringSplitOptions.RemoveEmptyEntries); var c = codes[l[0]]; var h = new StringBuilder();
    foreach (var n in names) { int i = Var(n, IT.Local, Id("local " + n)); h.Append($".localvar {Data.Variables[i].VarID} {n} {i}\n"); }
    try { c.Replace(Assembler.Assemble(h + string.Join("\n", l.Skip(2)), Data)); c.LocalsCount = (uint)names.Length + 1; Data.MaxLocalVarCount = Math.Max(Data.MaxLocalVarCount, c.LocalsCount); }
    catch (Exception e) { if (bad++ < 15) Console.WriteLine("Q BAD " + l[0] + " " + e.Message.Split('\n')[0]); }
}
var used = new HashSet<string>(); UndertaleCode Get(string n) { if (codes.TryGetValue(n, out var c)) { used.Add(n); return c; } return null; }
int miss = 0; void Miss(string n) { if (miss++ < 15) Console.WriteLine("Q no code for " + n); }
foreach (var o in Data.GameObjects) for (int t = 0; t < o.Events.Count; t++) foreach (var e in o.Events[t]) {
    string s = ((EventType)t) == EventType.Collision ? Data.GameObjects[(int)e.EventSubtype].Name.Content : e.EventSubtype.ToString(), n = $"gml_Object_{o.Name.Content}_{(EventType)t}_{s}";
    foreach (var a in e.Actions) { a.CodeId = Get(n); if (a.CodeId == null) Miss(n); } }
foreach (var r in Data.Rooms) { r.CreationCodeId = Get($"gml_Room_{r.Name.Content}_Create"); for (int i = 0; i < r.GameObjects.Count; i++) { r.GameObjects[i].CreationCode = Get($"gml_RoomCC_{r.Name.Content}_{i}_Create"); r.GameObjects[i].PreCreateCode = Get($"gml_RoomCC_{r.Name.Content}_{i}_PreCreate"); } }
// functions that vita12.py added have no script entry yet
foreach (var l in files) if (l[0].StartsWith("gml_Script_vita_")) { Data.Scripts.Add(new UndertaleScript { Name = Data.Strings[Str(l[0])] }); if (fn.Add(l[0])) Data.Functions.Add(new UndertaleFunction { Name = Data.Strings[Str(l[0])], NameStringID = Str(l[0]) }); }
foreach (var s in Data.Scripts) { string n = s.Name.Content; s.Code = Get(n) ?? Get("gml_GlobalScript_" + n); if (s.Code == null) Miss("script " + n); }
Data.GlobalInitScripts.Clear(); foreach (var l in files) if (l[0].StartsWith("gml_GlobalScript_")) Data.GlobalInitScripts.Add(new UndertaleGlobalInit { Code = Get(l[0]) });
var left = codes.Keys.Where(k => !used.Contains(k)).ToList(); Console.WriteLine($"Q code {Data.Code.Count} vars {Data.Variables.Count} funcs {Data.Functions.Count}; assemble failures {bad}; missing links {miss}; unlinked {left.Count}: {string.Join(" ", left.Take(8))}");
