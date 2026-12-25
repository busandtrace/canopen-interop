"""CODESYS ScriptEngine entry point. Keep this file compatible with IronPython 2.7."""
import json
import os

CONVERTER = "1ce4a9c1-37d3-496c-9e80-cd99ad3807ee"
try:
    as_text = unicode
except NameError:
    as_text = str


def messages(host):
    result = []
    for category in host.get_message_categories():
        for item in host.get_message_objects(category=category):
            result.append(dict(category=as_text(category), severity=as_text(item.severity),
                               text=as_text(item.text)))
    return result


def describe(device):
    connectors = []
    for connector in device.connectors:
        params = []
        for parameter in connector.host_parameters:
            params.append(dict(id=as_text(parameter.id), name=as_text(parameter.name),
                               type=as_text(parameter.type_string)))
        connectors.append(dict(id=as_text(connector.connector_id), parameters=params))
    return dict(name=as_text(device.device_info.name), vendor=as_text(device.device_info.vendor),
                connectors=connectors)


def probe(repo, host, path, source_name, location, converter):
    result = dict(outcome="error", cleanup_ok=False, readback=False, source=source_name,
                  converter=CONVERTER)
    source = None
    stage = "setup"
    try:
        if any(s.name == source_name for s in repo.sources):
            raise ValueError("Source already registered")
        before = messages(host)
        source = repo.sources.add(name=source_name, location_url=location)
        if source is None or source.is_internal or source.name != source_name:
            raise ValueError("No isolated repository source")
        if list(repo.get_all_devices(name="", source=source)):
            raise ValueError("New source is not empty")
        stage = "convert"
        identity = repo.import_device(path=path, source=source, converter_factory_guid=converter,
                                      save_device_cache=True)
        stage = "readback"
        if identity is None:
            result.update(outcome="inconclusive", reason="No device ID returned")
        else:
            result["device_id"] = as_text(identity)
            devices = list(repo.get_all_devices(name="", source=source))
            if len(devices) == 1 and devices[0].device_id == identity:
                result.update(readback=True, outcome="imported")
                try:
                    result["device"] = describe(devices[0])
                except Exception as exc:
                    result["metadata_error"] = as_text(exc)
            else:
                result.update(outcome="inconclusive", reason="Device ID not confirmed in isolated source")
    except Exception as exc:
        # A converter exception can also mean a missing plug-in or an API mismatch.
        result.update(stage=stage, reason=as_text(exc),
                      outcome="inconclusive" if stage == "convert" else "error")
    finally:
        if source is not None and not source.is_internal and source.name == source_name:
            try:
                repo.sources.remove(source=source)
                result["cleanup_ok"] = not any(s.name == source_name for s in repo.sources)
            except Exception as exc:
                result.update(cleanup_error=as_text(exc))
        if not result["cleanup_ok"]:
            result["outcome"] = "error"
        if stage != "setup":
            try:
                after = messages(host)
                for previous in before:
                    if previous in after:
                        after.remove(previous)
                result["messages"] = after
            except Exception as exc:
                result.update(diagnostic_error=as_text(exc), outcome="error")
    return result


def main():
    from scriptengine import device_repository, system
    from System import BitConverter, Guid, Uri
    from System.Diagnostics import FileVersionInfo
    from System.IO import File
    from System.Security.Cryptography import SHA256

    request_path = os.environ["CANOPEN_INTEROP_REQUEST"]
    folder = os.path.dirname(request_path)
    with open(request_path, "r") as stream:
        request = json.load(stream)
    name = request["fixture"]
    if os.path.basename(name) != name or not name.endswith((".eds", ".dcf")):
        raise ValueError("Invalid fixture name")
    path = os.path.join(folder, name)
    sha = SHA256.Create()
    try:
        digest = BitConverter.ToString(sha.ComputeHash(File.ReadAllBytes(path))).replace("-", "").lower()
    finally:
        sha.Dispose()
    if digest != request["sha256"]:
        raise ValueError("Fixture changed")
    location = os.path.join(folder, "repository")
    os.mkdir(location)
    version = FileVersionInfo.GetVersionInfo(system.executable_filename).FileVersion
    reply = probe(device_repository, system, path, request["source"],
                  Uri(location + os.sep).AbsoluteUri, Guid(CONVERTER))
    reply.update(version=version, fixture=name, sha256=digest)
    with open(os.path.join(folder, "response.json"), "w") as stream:
        stream.write(json.dumps(reply, ensure_ascii=True))


if os.environ.get("CANOPEN_INTEROP_REQUEST"):
    main()
