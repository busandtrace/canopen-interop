using System.Globalization;
using System.Text.Json;
using CanKit.Pro.CANopen;
using libEDSsharp;

if (args.Length < 3 || args[0] is not ("cankit" or "editor"))
    return 2;

var output = Console.Out;
Console.SetOut(Console.Error);
var rows = new Dictionary<string, object>();
var addresses = args.Skip(2).Where(key => !key.StartsWith("M", StringComparison.Ordinal)).Select(key =>
{
    var parts = key.Split(':');
    return (key, index: ushort.Parse(parts[0], NumberStyles.HexNumber),
            sub: byte.Parse(parts[1], NumberStyles.HexNumber));
}).ToArray();

try
{
    if (args[0] == "cankit")
    {
        var device = CanOpenDeviceDescription.Load(args[1]);
        if (args.Contains("M1:2100") && device.Eds?.SupportedModules?.FirstOrDefault(m => m.ModuleNumber == 1) is { } module
            && module.FixedObjectDefinitions.TryGetValue(0x2100, out var item))
            rows["M1:2100"] = new { module = module.ProductName, name = item.ParameterName,
                type = (int?)item.DataType, initial = item.DefaultValue, parameter = item.ParameterValue };
        foreach (var diagnostic in device.ParseDiagnostics)
            Console.Error.WriteLine(diagnostic);
        foreach (var (key, index, sub) in addresses)
        {
            if (!device.Objects.Objects.TryGetValue(index, out var entry)) continue;
            var kind = (int)entry.ObjectType;
            if (kind == 7 && sub == 0)
                Add(key, kind, entry.ParameterName, (int?)entry.DataType,
                    entry.PdoMapping, entry.DefaultValue, entry.ParameterValue,
                    entry.SrdoMappingSpecified ? entry.SrdoMapping : null, entry.InvertedSrad);
            else if (entry.SubObjects.TryGetValue(sub, out var child))
                Add(key, kind, child.ParameterName, (int?)child.DataType,
                    child.PdoMapping, child.DefaultValue, child.ParameterValue);
        }
    }
    else
    {
        var device = new EDSsharp();
        device.Loadfile(args[1]);
        if (args.Contains("M1:2100") && device.modules.TryGetValue(1, out var module)
            && module.modulefixedobjects.TryGetValue(0x2100, out var item))
            rows["M1:2100"] = new { module = module.mi.ProductName, name = item.parameter_name,
                type = (int)item.datatype, initial = item.defaultvalue, parameter = item.actualvalue };
        foreach (var (key, index, sub) in addresses)
        {
            if (!device.ods.TryGetValue(index, out var entry)) continue;
            var kind = (int)entry.objecttype;
            if (kind == 7 && sub == 0)
                Add(key, kind, entry.parameter_name, (int)entry.datatype,
                    entry.PDOMapping, entry.defaultvalue, entry.actualvalue);
            else if (entry.subobjects.TryGetValue(sub, out var child))
                Add(key, kind, child.parameter_name, (int)child.datatype,
                    child.PDOMapping, child.defaultvalue, child.actualvalue);
        }
    }
    output.WriteLine(JsonSerializer.Serialize(rows));
    return 0;
}
catch (Exception error) when (error is not (FileNotFoundException or TypeLoadException or BadImageFormatException))
{
    Console.Error.WriteLine(error);
    return 1;
}

void Add(string key, int kind, string? name, int? type, bool pdo, string? initial, string? parameter,
    bool? srdo = null, string? inverse = null)
{
    rows.Add(key, new { kind, name, type, pdo, initial, parameter, srdo, inverse });
}
