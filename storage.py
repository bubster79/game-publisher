"""Private Blob Storage assets, streamed through App Service (including video ranges)."""
import os
import mimetypes
from functools import lru_cache
from azure.identity import DefaultAzureCredential
from azure.storage.blob import BlobServiceClient
from azure.core.exceptions import ResourceNotFoundError
from flask import Response, abort, request

# Azure checks the identity against the Storage Blob Data Reader role.
# No account access key is required by the application.
# Reuse the storage connection and authenticate with Azure managed identity.
@lru_cache(maxsize=1)
def container():
    service = BlobServiceClient(
        account_url=os.environ['BLOB_ACCOUNT_URL'],
        credential=DefaultAzureCredential(),
    )
    return service.get_container_client(os.getenv('BLOB_CONTAINER', 'game-assets'))

# Retrieve private files without giving the browser a storage account key.
def serve_blob(path, release):
    # Each published release has its own asset folder in the private container.
    blob = container().get_blob_client(f'{release}/{path}')
    try:
        props = blob.get_blob_properties()
        size = props.size
        mime = mimetypes.guess_type(path)[0] or 'application/octet-stream'
        headers = {
            'Accept-Ranges': 'bytes',
            'Cache-Control': 'private, no-store',
            'Content-Type': mime,
        }
        status = 200
        offset = 0
        length = size
        # Video players request a byte range when seeking or resuming playback.
        if request.headers.get('Range'):
            rng = request.range
            if not rng or rng.units != 'bytes' or len(rng.ranges) != 1:
                return Response(status=416, headers={'Content-Range': f'bytes */{size}'})
            start_end = rng.range_for_length(size)
            if not start_end:
                return Response(status=416, headers={'Content-Range': f'bytes */{size}'})
            offset, end = start_end
            length = end - offset
            status = 206
            headers['Content-Range'] = f'bytes {offset}-{end - 1}/{size}'
        headers['Content-Length'] = str(length)
        if request.method == 'HEAD' or not length:
            return Response(status=status, headers=headers)
        # Stream the file in chunks rather than loading it all into memory.
        stream = blob.download_blob(offset=offset, length=length)
        return Response(stream.chunks(), status=status, headers=headers, direct_passthrough=True)
    except ResourceNotFoundError:
        abort(404)
