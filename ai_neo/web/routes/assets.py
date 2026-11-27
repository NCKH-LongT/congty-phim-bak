"""Assets HTTP routes; return True after handling a request."""

from ai_neo.store import NotFound
from ai_neo.web.patterns import CHARACTER_FILE_PATH, EXPORT_FILE_PATH, ARTIFACT_PATH, VIDEO_TAKE_PATH


class AssetsRoutes:
    def read_assets(self, user):
        path = self.path_only
        character_file = CHARACTER_FILE_PATH.fullmatch(path)
        if character_file:
            if not user:
                raise NotFound
            self.respond_file(self.server.store.character_asset_file(user["id"], *character_file.groups()),
                              "model/gltf-binary")
            return True
        take_match = VIDEO_TAKE_PATH.fullmatch(path)
        if take_match:
            if not user:
                self.redirect("/login")
                return True
            take = self.server.store.video_take(user["id"], take_match[1], take_match[2])
            if not take["file_name"]:
                raise NotFound
            video = self.server.store.path.parent / "videos" / take_match[1] / take["file_name"]
            if not video.is_file():
                raise NotFound
            self.respond_file(video, "video/mp4")
            return True
        export_file = EXPORT_FILE_PATH.fullmatch(path)
        if export_file:
            if not user:
                self.redirect("/login")
                return True
            company_id, export_id, extension = export_file.groups()
            item = self.server.store.timeline_export(user["id"], company_id, export_id)
            if item["status"] not in ("review", "approved"):
                raise NotFound
            name = {"mp4":item["file_name"], "srt":item["srt_name"], "txt":item["cue_name"]}[extension]
            if name != f"{export_id}.{extension}":
                raise NotFound
            target = self.server.store.path.parent / "exports" / company_id / name
            if not target.is_file():
                raise NotFound
            self.respond_file(target, {"mp4":"video/mp4", "srt":"application/x-subrip; charset=utf-8",
                                       "txt":"text/plain; charset=utf-8"}[extension])
            return True
        artifact_match = ARTIFACT_PATH.fullmatch(path)
        if artifact_match:
            if not user:
                self.redirect("/login")
                return True
            image = self.server.store.artifact(user["id"], artifact_match[1], artifact_match[2])
            mime = "image/png" if image.suffix == ".png" else "image/jpeg"
            self.respond(image.read_bytes(), content_type=mime)
            return True
        return False
