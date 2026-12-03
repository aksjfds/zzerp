from typing import BinaryIO
from urllib.parse import quote

from fastapi import BackgroundTasks
from fastapi.responses import StreamingResponse


def report_download(content: BinaryIO, filename: str, fallback: str) -> StreamingResponse:
    def chunks():
        with content:
            while chunk := content.read(256 * 1024):
                yield chunk

    cleanup = BackgroundTasks()
    cleanup.add_task(content.close)
    return StreamingResponse(chunks(), background=cleanup,
        media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={'Content-Disposition': f"attachment; filename={fallback}; filename*=UTF-8''{quote(filename)}",
                 'Cache-Control': 'no-store'})
