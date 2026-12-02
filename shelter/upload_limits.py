from django.conf import settings
from django.core.exceptions import RequestDataTooBig
from django.core.files.uploadhandler import FileUploadHandler


class AggregateUploadLimit(FileUploadHandler):
    """Count file bytes even when the client omits Content-Length."""

    def __init__(self, request):
        super().__init__(request)
        self.received = 0

    def receive_data_chunk(self, raw_data, start):
        self.received += len(raw_data)
        if self.received > settings.MAX_REQUEST_SIZE_MB * 1024 * 1024:
            raise RequestDataTooBig("Upload exceeds the configured request limit.")
        return raw_data

    def file_complete(self, file_size):
        return None
