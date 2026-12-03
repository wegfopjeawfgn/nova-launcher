"""Modrinth catalog and verified downloads for an instance."""
import hashlib
import json
import os
from pathlib import Path
import re
import time
import shutil
from tempfile import TemporaryDirectory
from urllib.parse import urljoin, urlsplit
import uuid
import zipfile

import requests

import motor
import progreso

API = "https://api.modrinth.com/v2"
DESTINATIONS = {"mod": ("mods", ".jar"), "shader": ("shaderpacks", ".zip"),
                "resourcepack": ("resourcepacks", ".zip")}
CURSEFORGE_CDN = {"edge.forgecdn.net", "mediafilez.forgecdn.net", "media.forgecdn.net"}
PACK_LOADERS = {"forge": "forge", "neoforge": "neoforge", "fabric-loader": "fabric",
                "quilt-loader": "quilt"}


def api(path, **params):
    response = requests.get(API + path, params=params, timeout=20,
                            headers={"User-Agent": motor.USER_AGENT})
    response.raise_for_status()
    return response.json()


def search(query, category, instance, offset=0, *, order="relevance", tag=None, compatible=True):
    facets = [[f"project_type:{category}"]]
    if category != "modpack" and compatible:
        facets.append([f"versions:{instance['version']}"])
        if category == "mod":
            facets.append([f"categories:{instance['loader']}"])
    if tag:
        facets.append([f"categories:{tag}"])
    return api("/search", query=query, facets=json.dumps(facets), limit=18, offset=offset, index=order)


def versions_by_hash(hashes):
    hashes = list(hashes)
    matches = {}
    for start in range(0, len(hashes), 100):
        batch = hashes[start:start + 100]
        response = requests.post(f"{API}/version_files", timeout=8,
                                 json={"hashes": batch, "algorithm": "sha512"},
                                 headers={"User-Agent": motor.USER_AGENT})
        response.raise_for_status()
        matches.update({digest: version for digest, version in response.json().items()
                        if digest in batch})
    return matches


def updates_by_hash(hashes, instance):
    """Latest compatible version per installed sha512, in one POST per 100 files."""
    hashes = list(hashes)
    found = {}
    for start in range(0, len(hashes), 100):
        response = requests.post(f"{API}/version_files/update", timeout=15,
                                 json={"hashes": hashes[start:start + 100], "algorithm": "sha512",
                                       "loaders": [instance["loader"]],
                                       "game_versions": [instance["version"]]},
                                 headers={"User-Agent": motor.USER_AGENT})
        response.raise_for_status()
        found.update(response.json())
    return found


def releases(project, category, instance):
    params = {}
    if category != "modpack":
        params["game_versions"] = json.dumps([instance["version"]])
    if category == "mod":
        params["loaders"] = json.dumps([instance["loader"]])
    return api(f"/project/{project}/version", **params)


def speed_report(progress, label):
    """Adapter from fetch_file's byte counters to the one-line messages the views already show."""
    return lambda received, total, elapsed, resumed: progress(
        f"{label} · {progreso.describe(received, total, elapsed, resumed_from=resumed)}")


def download(version, destination, suffix, progress=None):
    files = [item for item in version["files"] if item["filename"].endswith(suffix)]
    if not files:
        raise ValueError(f"La publicación no incluye archivos {suffix}.")
    item = next((entry for entry in files if entry["primary"]), files[0])
    name = item["filename"]
    if name != Path(name).name or not item["url"].startswith("https://cdn.modrinth.com/"):
        raise ValueError("El archivo tiene una ruta de descarga inválida.")
    destination.mkdir(parents=True, exist_ok=True)
    target = destination / name
    fetch_file(item["url"], target, item["hashes"]["sha512"], progress=progress)
    return target


def fetch_file(url, target, expected, *, algorithm="sha512", size=None, progress=None):
    """Download and verify, retrying a cut connection up to three times. Each retry resumes the
    partial file when the server supports byte ranges (see _fetch_once)."""
    for attempt in range(3):
        try:
            return _fetch_once(url, target, expected, algorithm=algorithm, size=size, progress=progress)
        except (requests.ConnectionError, requests.Timeout, requests.exceptions.ChunkedEncodingError):
            if attempt == 2:
                raise
            time.sleep(1.5 * (attempt + 1))


def _fetch_once(url, target, expected, *, algorithm, size, progress):
    """Download to `target` and verify it. A download that is cut off is kept as `target.part` and the
    next call resumes it when the server allows byte ranges. `progress(received, total, elapsed, resumed)`
    is called a few times per second. The file only gets its final name after the checksum matches."""
    target = Path(target)
    if target.exists():
        raise FileExistsError(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    resumed = part.stat().st_size if part.is_file() else 0
    started = time.monotonic()
    last_report = 0.0
    for attempt in range(4):
        if size is not None:
            parsed = urlsplit(url)
            if parsed.scheme != "https" or parsed.netloc not in CURSEFORGE_CDN:
                raise ValueError("Servidor de descarga de CurseForge no compatible.")
        headers = {"User-Agent": motor.USER_AGENT}
        if resumed:
            headers["Range"] = f"bytes={resumed}-"
        with requests.get(url, timeout=45, stream=True, headers=headers,
                          allow_redirects=size is None) as response:
            if size is not None and response.is_redirect:
                url = urljoin(url, response.headers["Location"])
                continue
            if resumed and response.status_code == 416:  # the partial file does not fit: start over
                part.unlink(missing_ok=True)
                resumed = 0
                continue
            response.raise_for_status()
            if size is not None and response.status_code not in (200, 206):
                raise ValueError("Respuesta de descarga inesperada.")
            appending = bool(resumed) and response.status_code == 206 and \
                str(response.headers.get("Content-Range", "")).startswith(f"bytes {resumed}-")
            digest = hashlib.new(algorithm)
            received = 0
            if appending:
                with part.open("rb") as previous:  # hash what is already on disk
                    for block in iter(lambda: previous.read(1024 * 256), b""):
                        digest.update(block)
                        received += len(block)
            else:
                resumed = 0
            total = None
            if size is not None:
                total = size
            elif str(response.headers.get("Content-Length", "")).isdigit():
                total = received + int(response.headers["Content-Length"])
            try:
                with part.open("ab" if appending else "wb") as output:
                    for chunk in response.iter_content(1024 * 256):
                        received += len(chunk)
                        if size is not None and received > size:
                            raise ValueError("La descarga excede el tamaño anunciado.")
                        output.write(chunk)
                        digest.update(chunk)
                        now = time.monotonic()
                        if progress and now - last_report >= 0.25:
                            last_report = now
                            progress(received, total, now - started, resumed)
            except ValueError:
                part.unlink(missing_ok=True)
                raise
            break
    else:
        raise ValueError("Demasiadas redirecciones al descargar desde CurseForge.")
    if digest.hexdigest() != expected or (size is not None and received != size):
        part.unlink(missing_ok=True)
        raise ValueError(f"No coincide la suma de verificación de {target.name}.")
    part.replace(target)
    if progress:
        progress(received, total, time.monotonic() - started, resumed)


def install_content(folder, instance, category, version, *, update=False, progress=lambda _: None):
    subfolder, suffix = DESTINATIONS[category]
    destination = folder / "game" / subfolder
    resolved = {}
    root_project = version["project_id"]

    def resolve(release):
        project = release["project_id"]
        if project in resolved:
            if resolved[project]["id"] != release["id"]:
                raise ValueError("Dos dependencias requieren versiones distintas del mismo mod.")
            return
        previous = installed.get(project)
        if previous and previous["id"] != release["id"] and not (update and project == root_project):
            raise ValueError("Ya hay otra versión instalada. Quitala desde Contenido instalado.")
        if category == "mod" and (instance["version"] not in release["game_versions"]
                                  or instance["loader"] not in release["loaders"]):
            raise ValueError("Una dependencia no es compatible con esta instancia.")
        resolved[project] = release
        for dependency in release["dependencies"]:
            if dependency["dependency_type"] != "required" or category != "mod":
                continue
            if dependency["version_id"]:
                resolve(api(f"/version/{dependency['version_id']}"))
            elif dependency["project_id"]:
                choices = releases(dependency["project_id"], category, instance)
                if not choices:
                    raise ValueError("No se encontró una versión compatible de una dependencia.")
                resolve(choices[0])
            else:
                raise ValueError(f"Instalá primero la dependencia {dependency['file_name']}.")

    with motor.instance_lock(folder), TemporaryDirectory(dir=folder) as temp:
        installed = motor.read(folder / "downloads.json", {})
        previous = installed.get(root_project)
        old = None
        if update:
            if category != "mod" or not previous or previous["category"] != "mod":
                raise ValueError("Este mod no está administrado por Nova.")
            if previous["id"] == version["id"]:
                return
            old = destination / previous["file"]
            if not old.is_file():
                old = old.with_name(old.name + ".disabled")
            if not old.is_file():
                raise ValueError("El archivo de la versión actual no está en la instancia.")
        resolve(version)
        staged = {}
        for number, (project, release) in enumerate(resolved.items(), 1):
            previous = installed.get(project)
            if previous and not (update and project == root_project):
                existing = destination / previous["file"]
                if existing.is_file() or existing.with_name(existing.name + ".disabled").is_file():
                    continue
            label = f"Descargando {number}/{len(resolved)} · {release['name']}"
            progress(label)
            file = download(release, Path(temp), suffix, progress=speed_report(progress, label))
            target = destination / file.name
            disabled = target.with_name(target.name + ".disabled")
            if any(candidate.exists() and candidate != old for candidate in (target, disabled)):
                raise ValueError(f"Ya existe {file.name} en la instancia.")
            staged[project] = file
        progress("Guardando contenido verificado…")
        destination.mkdir(parents=True, exist_ok=True)
        placed = []
        backup = None
        try:
            for project, file in staged.items():
                target = destination / file.name
                entry = {"id": resolved[project]["id"], "file": file.name,
                         "category": category, "name": resolved[project]["name"]}
                if old and project == root_project:
                    prior = {k: v for k, v in installed[project].items() if k != "rollback"}
                    token = uuid.uuid4().hex
                    backup = folder / "mod-backups" / token
                    backup.parent.mkdir(exist_ok=True)
                    old.rename(backup)
                    entry["rollback"] = {"token": token, "entry": prior}
                    if old.name.endswith(".disabled"):
                        target = target.with_name(target.name + ".disabled")
                file.rename(target)
                placed.append(target)
                installed[project] = entry
            motor.save(folder / "downloads.json", installed)
        except OSError:
            for file in placed:
                file.unlink(missing_ok=True)
            if backup and backup.exists():
                backup.rename(old)
            raise


def restore_mod(folder, project):
    with motor.instance_lock(folder), TemporaryDirectory(dir=folder) as temp:
        database = folder / "downloads.json"
        entries = motor.read(database, {})
        current = entries.get(project)
        if not current or not current.get("rollback"):
            raise ValueError("No hay una versión anterior guardada.")
        rollback = current["rollback"]
        backup = folder / "mod-backups" / rollback["token"]
        mods = folder / "game" / "mods"
        active = mods / current["file"]
        disabled = not active.is_file()
        if disabled:
            active = active.with_name(active.name + ".disabled")
        previous = rollback["entry"]
        target = mods / (previous["file"] + (".disabled" if disabled else ""))
        alternate = mods / (previous["file"] + ("" if disabled else ".disabled"))
        if not active.is_file() or not backup.is_file():
            raise ValueError("Falta el archivo instalado o su copia anterior.")
        if alternate.exists() or (target.exists() and target != active):
            raise ValueError("Ya hay un archivo con el nombre de la versión anterior.")
        displaced = Path(temp) / "current.jar"
        active.rename(displaced)
        try:
            backup.rename(target)
            entries[project] = previous
            motor.save(database, entries)
        except OSError:
            if target.exists():
                target.rename(backup)
            displaced.rename(active)
            raise


def pack_path(name):
    path = Path(name)
    if (path.is_absolute() or path.drive or not path.parts or ".." in path.parts
            or "\\" in name or ":" in name):
        raise ValueError("El modpack contiene una ruta inválida.")
    if os.name == "nt" and any(
        component.endswith((" ", ".")) or re.search(r'[<>"|?*\x00-\x1f]', component)
        or re.fullmatch(r"(?i:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])",
                        component.split(".", 1)[0])
        for component in path.parts
    ):
        raise ValueError("El modpack contiene un nombre de archivo no compatible con Windows.")
    return path


def curseforge_dependencies(manifest):
    if (manifest.get("manifestType") != "minecraftModpack"
            or manifest.get("manifestVersion") != 1):
        raise ValueError("El ZIP no contiene un manifiesto de CurseForge compatible.")
    minecraft = manifest["minecraft"]
    deps = {"minecraft": minecraft["version"]}
    loaders = minecraft["modLoaders"]
    if loaders:
        primary = next((item for item in loaders if item.get("primary")), loaders[0])
        name, separator, version = primary["id"].partition("-")
        loader = {"fabric": "fabric-loader", "quilt": "quilt-loader"}.get(name, name)
        if not separator or loader not in PACK_LOADERS:
            raise ValueError("El modpack requiere un loader que Nova no reconoce.")
        deps[loader] = version
    validate_pack_dependencies(deps)
    return deps


class ManualPackFile(ValueError):
    pass


def cached_pack_file(target, digest, algorithm, retrieve):
    expected_length = {"sha1": 40, "sha512": 128}[algorithm]
    if not re.fullmatch(rf"[0-9a-f]{{{expected_length}}}", digest):
        raise ValueError("El modpack contiene una suma de verificación inválida.")
    cache = motor.ROOT / "pack-cache"
    motor.ROOT.mkdir(parents=True, exist_ok=True)
    with motor.file_lock(motor.ROOT / ".pack-cache.lock", blocking=True):
        cache.mkdir(exist_ok=True)
        stored = cache / f"{algorithm}-{digest}"
        if stored.is_file():
            with stored.open("rb") as source:
                valid = hashlib.file_digest(source, algorithm).hexdigest() == digest
            if not valid:
                stored.unlink()
        if not stored.exists():
            with TemporaryDirectory(dir=cache) as temporary:
                staged = Path(temporary) / "file"
                retrieve(staged)
                staged.rename(stored)
        target.parent.mkdir(parents=True, exist_ok=True)
        with stored.open("rb") as source, target.open("xb") as destination:
            shutil.copyfileobj(source, destination)


def curseforge_index(manifest, game, api_key, progress, manual_dir=None):
    deps = curseforge_dependencies(manifest)
    override = manifest.get("overrides", "overrides")
    prefix = pack_path(override).as_posix() + "/" if override else None
    files = [item for item in manifest["files"] if item.get("required", True)]
    if len(files) > 2000:
        raise ValueError("El manifiesto contiene demasiados archivos.")
    if files and not api_key:
        raise ValueError("Este ZIP referencia archivos de CurseForge. Ingresá una clave de API al importarlo.")
    with requests.Session() as session:
        for number, item in enumerate(files, 1):
            project, file_id = item["projectID"], item["fileID"]
            if any(type(value) is not int or value <= 0 for value in (project, file_id)):
                raise ValueError("El manifiesto contiene un identificador inválido.")
            progress(f"CurseForge · {number}/{len(files)} · archivo {file_id}")
            response = session.get(
                f"https://api.curseforge.com/v1/mods/{project}/files/{file_id}",
                headers={"x-api-key": api_key, "User-Agent": motor.USER_AGENT},
                timeout=20, allow_redirects=False,
            )
            if response.status_code != 200:
                raise ValueError(f"CurseForge devolvió HTTP {response.status_code} para el archivo {file_id}.")
            entry = response.json()["data"]
            name = entry["fileName"]
            url = entry.get("downloadUrl")
            if (pack_path(name).parts != (name,)
                    or entry["id"] != file_id or entry["modId"] != project):
                raise ValueError("CurseForge devolvió un archivo inesperado.")
            suffix = Path(name).suffix.lower()
            if suffix == ".jar":
                directory = "mods"
            elif suffix == ".zip":
                response = session.get(
                    f"https://api.curseforge.com/v1/mods/{project}",
                    headers={"x-api-key": api_key, "User-Agent": motor.USER_AGENT},
                    timeout=20, allow_redirects=False,
                )
                if response.status_code != 200:
                    raise ValueError(f"No se pudo identificar el tipo de archivo {file_id}.")
                directory = {12: "resourcepacks", 6552: "shaderpacks"}.get(
                    response.json()["data"]["classId"])
            else:
                directory = None
            if not directory:
                raise ValueError(f"Tipo de contenido de CurseForge no compatible: {name}.")
            sha1 = next((item["value"] for item in entry["hashes"] if item["algo"] == 1), "")
            size = entry["fileLength"]
            if not re.fullmatch(r"[0-9a-fA-F]{40}", sha1) or not 0 < size <= 512 * 1024**2:
                raise ValueError(f"No se puede verificar el archivo {file_id}.")
            label = f"Descargando {number}/{len(files)} · {name}"
            progress(label)
            digest = sha1.lower()

            def retrieve(target):
                if url:
                    fetch_file(url, target, digest, algorithm="sha1", size=size,
                               progress=speed_report(progress, label))
                    return
                source = manual_dir / name if manual_dir else None
                if not source or not source.is_file():
                    raise ManualPackFile(f"Descarga manual requerida para {name} · proyecto {project}, archivo {file_id}.")
                if source.stat().st_size != size:
                    raise ManualPackFile(f"El tamaño de {name} no coincide con la publicación esperada.")
                with source.open("rb") as stream, target.open("xb") as output:
                    checksum = hashlib.sha1()
                    remaining = size
                    while remaining:
                        data = stream.read(min(remaining, 256 * 1024))
                        if not data:
                            break
                        remaining -= len(data)
                        checksum.update(data)
                        output.write(data)
                    if remaining or stream.read(1) or checksum.hexdigest() != digest:
                        raise ManualPackFile(f"El archivo {name} no coincide con la publicación esperada.")

            cached_pack_file(game / directory / name, digest, "sha1", retrieve)
    return manifest["name"], deps, (prefix,) if prefix else ()


def validate_pack_dependencies(deps):
    if "minecraft" not in deps or set(deps) - {"minecraft", *PACK_LOADERS} or len(deps) > 2:
        raise ValueError("El modpack requiere un loader que Nova no reconoce.")
    if any(not isinstance(v, str) or not re.fullmatch(r"[A-Za-z0-9._+-]+", v)
           or v in {".", ".."} for v in deps.values()):
        raise ValueError("El modpack tiene una versión inválida.")


def read_pack_index(pack):
    names = pack.namelist()
    for manifest in ("modrinth.index.json", "nova-pack.json", "manifest.json"):
        if manifest in names:
            info = pack.getinfo(manifest)
            if names.count(manifest) != 1 or info.file_size > 10_000_000:
                raise ValueError("El índice del modpack es inválido o demasiado grande.")
            return manifest, json.loads(pack.read(info))
    raise ValueError("El archivo no contiene un índice de Modrinth, CurseForge o Nova.")


def pack_summary(path):
    with zipfile.ZipFile(path) as pack:
        manifest, index = read_pack_index(pack)
    deps = (curseforge_dependencies(index) if manifest == "manifest.json"
            else index["dependencies"])
    validate_pack_dependencies(deps)
    loader = next((key for key in PACK_LOADERS if key in deps), None)
    needs_key = manifest == "manifest.json" and any(
        item.get("required", True) for item in index["files"])
    return (index["name"], deps["minecraft"],
            motor.LOADERS[PACK_LOADERS[loader]] if loader else "Vanilla", needs_key)


def import_pack(path, memory, api_key="", *, project=None, progress=lambda _: None, manual_dir=None):
    parent = motor.ROOT / "instances"
    parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path) as pack, TemporaryDirectory(dir=parent) as temporary:
        manifest_name, index = read_pack_index(pack)
        staged = Path(temporary) / "instance"
        game = staged / "game"
        game.mkdir(parents=True)
        if manifest_name == "manifest.json":
            name, deps, prefixes = curseforge_index(
                index, game, api_key or os.environ.get("CURSEFORGE_API_KEY", ""), progress, manual_dir)
            modrinth_files = ()
        elif manifest_name == "nova-pack.json":
            if index["formatVersion"] != 1:
                raise ValueError("Formato de ZIP Nova no compatible.")
            name, deps = index["name"], index["dependencies"]
            validate_pack_dependencies(deps)
            prefixes, modrinth_files = ("overrides/",), ()
        else:
            if index["game"] != "minecraft" or index["formatVersion"] != 1:
                raise ValueError("Formato de modpack no compatible.")
            name, deps = index["name"], index["dependencies"]
            validate_pack_dependencies(deps)
            prefixes = ("overrides/", "client-overrides/")
            modrinth_files = index["files"]
        loader = next((key for key in PACK_LOADERS if key in deps), None)
        required = [item for item in modrinth_files
                    if item.get("env", {}).get("client", "required") == "required"]
        for number, item in enumerate(required, 1):
            label = f"Descargando {number}/{len(required)} · {item['path']}"
            progress(label)
            target = game / pack_path(item["path"])
            mirrors = [url for url in item["downloads"] if url.startswith((
                "https://cdn.modrinth.com/", "https://github.com/",
                "https://raw.githubusercontent.com/", "https://gitlab.com/",
            ))]
            if not mirrors:
                raise ValueError("El modpack incluye un archivo de un servidor no compatible.")
            if target.exists():
                raise ValueError(f"El modpack repite la ruta {item['path']}.")
            digest = item["hashes"]["sha512"].lower()

            def retrieve(staged):
                for url in mirrors:
                    try:
                        fetch_file(url, staged, digest, progress=speed_report(progress, label))
                    except (requests.RequestException, ValueError) as error:
                        staged.unlink(missing_ok=True)
                        last_error = error
                    else:
                        return
                raise ValueError(f"No se pudo verificar {item['path']}: {last_error}") from last_error

            cached_pack_file(target, digest, "sha512", retrieve)
        progress("Copiando los archivos incluidos…")
        extracted = 0
        for prefix in prefixes:
            for entry in pack.infolist():
                if entry.is_dir() or not entry.filename.startswith(prefix):
                    continue
                extracted += entry.file_size
                if extracted > 4 * 1024**3:
                    raise ValueError("Los archivos incluidos superan los 4 GiB.")
                target = game / pack_path(entry.filename.removeprefix(prefix))
                target.parent.mkdir(parents=True, exist_ok=True)
                with pack.open(entry) as source, target.open("wb") as destination:
                    shutil.copyfileobj(source, destination)
        settings = {**motor.DEFAULTS, "name": name[:40], "memory": memory,
                    "artwork": 1, "version": deps["minecraft"], "pack": True,
                    "loader": PACK_LOADERS[loader] if loader else "vanilla",
                    "loader_version": deps[loader] if loader else ""}
        if manifest_name == "nova-pack.json" and settings["loader_version"] == "auto":
            settings["loader_version"] = ""
        if project:
            settings["modrinth_pack"] = project
        progress("Guardando instancia…")
        motor.save(staged / "instance.json", settings)
        return staged.rename(parent / uuid.uuid4().hex)


def install_pack(version, memory, *, progress=lambda _: None):
    with TemporaryDirectory() as temporary:
        return import_pack(download(version, Path(temporary), ".mrpack"), memory,
                           project=version["project_id"], progress=progress)
