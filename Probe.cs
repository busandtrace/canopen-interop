using System.Text.Json;
using CanKit.Pro.CANopen;
using libEDSsharp;

if (args.Length != 2 || args[0] is not ("cankit" or "editor"))
    return 2;

var output = Console.Out;
Console.SetOut(Console.Error);
const ushort index = 0x2000;
try
{
    if (args[0] == "cankit")
    {
        var device = CanOpenDeviceDescription.Load(args[1]);
        var entry = device.Objects.Objects[index];
        foreach (var diagnostic in device.ParseDiagnostics)
            Console.Error.WriteLine(diagnostic);
        Emit(entry.ParameterName, (int)entry.DataType!, entry.PdoMapping,
            entry.DefaultValue, entry.ParameterValue);
    }
    else
    {
        var device = new EDSsharp();
        device.Loadfile(args[1]);
        var entry = device.ods[index];
        Emit(entry.parameter_name, (int)entry.datatype, entry.PDOMapping,
            entry.defaultvalue, entry.actualvalue);
    }
    return 0;
}
catch (Exception error) when (error is not (FileNotFoundException or TypeLoadException or BadImageFormatException))
{
    Console.Error.WriteLine(error);
    return 1;
}

void Emit(string? name, int type, bool pdo, string? initial, string? parameter)
{
    output.WriteLine(JsonSerializer.Serialize(new { name, type, pdo, initial, parameter }));
}
