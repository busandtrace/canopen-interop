"""Isolated OD features and deliberately inconsistent inputs."""
from structures import group


def srdo(base):
    header = base.split("[2000]\n")[0].replace(
        "SupportedObjects=0\n", "SupportedObjects=2\n1=0x1301\n2=0x1381\n")
    header = header.replace("SupportedObjects=1\n1=0x2000", "SupportedObjects=2\n1=0x2000\n2=0x2001")
    comm = group(0x1301, "Safety communication", [
        ("Highest sub-index", 5, "ro", 6, 0, None),
        ("Direction", 5, "rw", 1, 0, None),
        ("Refresh time", 6, "rw", 50, 0, None),
        ("Validation time", 5, "rw", 10, 0, None),
        ("Transmission type", 5, "ro", 254, 0, None),
        ("Primary COB-ID", 7, "rw", "0x101", 0, None),
        ("Inverse COB-ID", 7, "rw", "0x102", 0, None),
    ])
    mapping = group(0x1381, "Safety mapping", [
        ("Mapped objects", 5, "rw", 2, 0, None),
        ("Normal", 7, "rw", "0x20000010", 0, None),
        ("Inverse", 7, "rw", "0x20010010", 0, None),
    ])
    objects = """[2000]
ParameterName=Position
ObjectType=0x7
DataType=0x0006
AccessType=ro
DefaultValue=42
PDOMapping=0
SRDOMapping=1
InvertedSRAD=0x200100

[2001]
ParameterName=Inverse position
ObjectType=0x7
DataType=0x0006
AccessType=ro
DefaultValue=65493
PDOMapping=0
SRDOMapping=1
"""
    return header + comm + "\n" + mapping + "\n" + objects


def extra_cases(base):
    expected = {"2000:00": dict(type=6, initial=42, srdo=True, inverse=0x200100),
                "2001:00": dict(type=6, initial=65493, srdo=True)}
    for index, values in [(0x1301, (6, 1, 50, 10, 254, 0x101, 0x102)),
                          (0x1381, (2, 0x20000010, 0x20010010))]:
        for sub, value in enumerate(values):
            expected[f"{index:X}:{sub:02X}"] = dict(initial=value)
    yield "srdo.eds", srdo(base), expected
    module = """
[SupportedModules]
NrOfEntries=1

[M1ModuleInfo]
ProductName=Pressure module
ProductVersion=1
ProductRevision=2
OrderCode=PT-2

[M1FixedObjects]
NrOfEntries=1
1=0x2100

[M1Fixed2100]
ParameterName=Range
ObjectType=0x7
DataType=0x0006
AccessType=ro
DefaultValue=250
PDOMapping=0
"""
    yield "module.eds", base + module, {
        "2000:00": dict(name="Pressure", initial=42),
        "M1:2100": dict(module="Pressure module", name="Range", type=6, initial=250)
    }
    for name, dtype, literal, value in [
        ("domain", 15, None, None),
        ("octets", 10, "00A5FF10", "00a5ff10"),
        ("visible", 9, "Valve A", "Valve A"),
        ("real32", 8, "12.5", 12.5),
        ("u64", 27, "18446744073709551615", 18446744073709551615),
    ]:
        text = base.replace("DataType=0x0006", f"DataType=0x{dtype:04X}")
        text = text.replace("DefaultValue=42\n", "" if literal is None else f"DefaultValue={literal}\n")
        fields = dict(type=dtype, name="Pressure", pdo=False)
        if literal is not None:
            fields["initial"] = value
        yield name + ".eds", text, {"2000:00": fields}


def negative_cases(base):
    yield "missing-index.eds", base.replace("1=0x2000", "1=0x2002"), "Dangling manufacturer object reference"
    yield "duplicate.eds", base + "\n[2000]\nParameterName=Other\n", "Repeated section"
    yield "bad-type.eds", base.replace("DataType=0x0006", "DataType=invalid"), "Nonnumeric data type"
    yield "bad-srdo.eds", srdo(base).replace("0x20010010", "0x20010008"), "Unequal paired mapping widths"
