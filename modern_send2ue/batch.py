# SPDX-FileCopyrightText: 2026 JMF
# SPDX-License-Identifier: GPL-3.0-or-later

"""Sequential export/import queue. tick() is called only by Blender's main timer."""
from .ue_scripts import parse_import_result


class SendBatch:
    def __init__(self, groups, export_group, submit, notify, *, keep_sources=False):
        self.groups = tuple(groups)
        self.export_group = export_group
        self.submit = submit
        self.notify = notify
        self.keep_sources = keep_sources
        self.index = 0
        self.future = None
        self.export = None
        self.completed = []
        self.assets = set()
        self.error = ""
        self.done = False
        self.last_result = None

    def tick(self):
        if self.done:
            return None
        group = self.groups[self.index]
        try:
            if self.future is None:
                self.notify("exporting", self, group, "")
                self.export = self.export_group(group)
                self.export.keep_source = self.keep_sources
                self.future = self.submit(group, self.export)
                self.notify("importing", self, group, "")
                return 0.1
            if not self.future.done():
                return 0.1
            imported = parse_import_result(self.future.result())
            self.last_result = imported
            self.completed.append(group.name)
            self.assets.update(imported["assets"])
            cleanup_warning = ""
            if not self.export.keep_source:
                try:
                    self.export.cleanup()
                except OSError as exc:
                    cleanup_warning = f"Source cleanup failed: {self.export.path}: {exc}"
            self.notify("completed", self, group, cleanup_warning)
            self.future = None
            self.export = None
            self.index += 1
            self.done = self.index == len(self.groups)
            if self.done:
                self.notify("finished", self, group, "")
                return None
            # Yield to Blender before exporting the next rig.
            return 0.1
        except Exception as exc:
            # Stop, including on timeout: UE may still be running the command.
            self.error = str(exc)
            if self.export is not None:
                self.error += f"; source retained: {self.export.path}"
            self.done = True
            self.notify("failed", self, group, self.error)
            return None
