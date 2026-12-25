"""Synthetic structured entries and the values we expect at selected addresses."""


def group(index, name, rows, kind=9):
    text = f"[{index:04X}]\nParameterName={name}\nObjectType=0x{kind:X}\nSubNumber={len(rows)}\n"
    for sub, (label, dtype, access, initial, mappable, parameter) in enumerate(rows):
        text += (f"\n[{index:04X}sub{sub:X}]\nParameterName={label}\nObjectType=0x7\n"
                 f"DataType=0x{dtype:04X}\nAccessType={access}\nDefaultValue={initial}\n"
                 f"PDOMapping={mappable}\n")
        if parameter is not None:
            text += f"ParameterValue={parameter}\n"
    return text


def structured_cases(base, node):
    header = base.split("[2000]\n")[0]
    count = ("Highest sub-index supported", 5, "ro", 2, 0, None)
    array = group(0x2000, "Channels", [
        count, ("Left", 6, "rw", 10, 1, None), ("Right", 6, "rw", 20, 1, None)
    ], kind=8)
    expected = {
        "2000:00": dict(kind=8, type=5, initial=2),
        "2000:01": dict(kind=8, name="Left", type=6, initial=10, pdo=True),
        "2000:02": dict(kind=8, name="Right", type=6, initial=20, pdo=True),
    }
    yield "array.eds", header + array, expected

    record = group(0x2000, "Channel", [
        count, ("Offset", 3, "rw", -12, 0, None), ("Flags", 5, "ro", "0x81", 1, None)
    ])
    yield "record.eds", header + record, {
        "2000:00": dict(kind=9, type=5, initial=2),
        "2000:01": dict(kind=9, name="Offset", type=3, initial=-12, pdo=False),
        "2000:02": dict(kind=9, name="Flags", type=5, initial=129, pdo=True),
    }

    compact = """[2000]
ParameterName=Channels
ObjectType=0x8
CompactSubObj=2
DataType=0x0006
AccessType=rw
DefaultValue=10
PDOMapping=1

[2000Name]
NrOfEntries=2
1=Left
2=Right
"""
    yield "compact.eds", header + compact, {
        **expected, "2000:02": expected["2000:02"] | {"initial": 10}
    }

    for filename, direction, expression, cob_id in [
        ("tpdo.eds", "TX", "$NODEID+0x180", 0x191),
        ("rpdo.eds", "RX", "$NODEID+0x200", 0x211),
        ("disabled.eds", "TX", "$NODEID+0x80000180", 0x80000191),
        ("extended.eds", "TX", "0x201ABCDE", 0x201ABCDE),
        ("full-pdo.eds", "TX", "$NODEID+0x180", 0x191),
        ("remap.dcf", "TX", "$NODEID+0x180", 0x191),
    ]:
        comm = 0x1800 if direction == "TX" else 0x1400
        mapping = comm + 0x200
        configured = filename.endswith(".dcf")
        prefix = header.replace(f"NrOf{direction}PDO=0", f"NrOf{direction}PDO=1")
        prefix = prefix.replace("SupportedObjects=0\n",
                                f"SupportedObjects=2\n1=0x{comm:X}\n2=0x{mapping:X}\n")
        if configured:
            prefix += f"[DeviceComissioning]\nNodeID={node}\nBaudrate=250\n\n"
        communication = group(comm, "PDO communication", [
            count, ("COB-ID", 7, "rw", expression, 0, "0x321" if configured else None),
            ("Transmission type", 5, "rw", 255, 0, None),
        ])
        full = filename == "full-pdo.eds"
        channels = array
        values = expected.copy()
        slots = [
            ("Mapped objects", 5, "rw", 4 if full else 2, 0, None),
            ("First", 7, "rw", "0x20000110", 0, "0x20000210" if configured else None),
            ("Second", 7, "rw", "0x20000210", 0, "0x20000110" if configured else None),
        ]
        if full:
            channels = group(0x2000, "Channels", [
                ("Highest sub-index supported", 5, "ro", 4, 0, None),
                ("Left", 6, "rw", 10, 1, None), ("Right", 6, "rw", 20, 1, None),
                ("Front", 6, "rw", 30, 1, None), ("Rear", 6, "rw", 40, 1, None),
            ], kind=8)
            slots.extend([("Third", 7, "rw", "0x20000310", 0, None),
                          ("Fourth", 7, "rw", "0x20000410", 0, None)])
            values.update({
                "2000:00": dict(kind=8, type=5, initial=4),
                "2000:03": dict(kind=8, name="Front", type=6, initial=30, pdo=True),
                "2000:04": dict(kind=8, name="Rear", type=6, initial=40, pdo=True),
                "1A00:03": dict(kind=9, type=7, initial=0x20000310),
                "1A00:04": dict(kind=9, type=7, initial=0x20000410),
            })
        entries = group(mapping, "PDO mapping", slots)
        yield filename, prefix + communication + "\n" + entries + "\n" + channels, {
            **values,
            f"{comm:X}:00": dict(kind=9, type=5, initial=2),
            f"{comm:X}:01": dict(kind=9, type=7, initial=cob_id,
                                 parameter=0x321 if configured else None),
            f"{comm:X}:02": dict(kind=9, type=5, initial=255),
            f"{mapping:X}:00": dict(kind=9, type=5, initial=4 if full else 2),
            f"{mapping:X}:01": dict(kind=9, type=7, initial=0x20000110,
                                    parameter=0x20000210 if configured else None),
            f"{mapping:X}:02": dict(kind=9, type=7, initial=0x20000210,
                                    parameter=0x20000110 if configured else None),
        }
