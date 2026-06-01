import os, re
import dropbox
import pandas as pd
from tqdm import tqdm
from pathlib import Path

# Updated on 15 Oct. 2023 @Qinfang Li



class DropboxFileManager:
    """Manage files via Dropbox SDK: list, upload, download, share, and delete files. 

    A given Dropbox folder path must start with "/".
    Reference on oauth2: https://stackoverflow.com/questions/70641660/how-do-you-get-and-use-a-refresh-token-for-the-dropbox-api-python-3-x

    IMPORTANT:
        ** Dropbox App must have the following permission permissions/scopes:
            1) files.metadata.write & files.metadata.read
            2) files.content.write & files.content.read
            3) sharing.write & sharing.read
        ** Auth types:
            1) Permanent access: 
                --> app_key
                --> app_secret
                --> oauth2_refresh_token
            2) Temporary access: 
                --> oauth2_access_token
        ** Accessibility:
            1) Clients with a permanent access are allowed to list, upload, download, share, and delete files. 
            2) Clients with a temporary access are limited to listing and downloading files only (excluding hidden files, such as .env).

    Args:
        app_key (str): Dropbox App Key
        app_secret (str): Dropbox App Secret
        oauth2_refresh_token (str): Dropbox App Oauth2 refresh token
        oauth2_access_token (str): Dropbox App Oauth2 access token
    
    Functions:
        1) dropbox_connect: Create a connection to Dropbox.
        2) dropbox_list_files: Return a Pandas dataframe of files in a given Dropbox folder path in the Apps directory.
        3) dropbox_download_file: Download a file from Dropbox to the local machine.
        4) dropbox_upload_file: Upload a file from the local machine to a path in the Dropbox app directory. 
                                The chunk size of files CANNOT exceed 4 * 1024 * 1024.
        5) dropbox_upload_large_file: Upload a large file from the local machine to a path in the Dropbox app directory. 
                                      The chunk size of files CAN exceed 4 * 1024 * 1024.
        6) dropbox_get_share_link: Get a shared link for a Dropbox file path.
        7) dropbox_delete_file: Delete the file or folder at a given path from Dropbox. 
    """
    def __init__(self, app_key=None, app_secret=None, oauth2_refresh_token=None, oauth2_access_token=None):
        self.app_key = app_key
        self.app_secret = app_secret
        self.oauth2_refresh_token = oauth2_refresh_token
        self.oauth2_access_token = oauth2_access_token
        self.dbx, self.auth_status = self.dropbox_connect()

    def dropbox_connect(self):
        """Create a permanent or temporary connection to Dropbox.

        Required attributes:
            Method 1 (prioritised) - To get permanent access, pass in:
                1) app_key
                2) app_secret
                3) oauth2_refresh_token

            Method 2 - To get temporary access (i.e., access token will expire and be auto-refreshed), pass in:
                1) oauth2_access_token

        Returns:
            dbx: Dropbox client with credentials.
        """
        # permanent access
        if self.app_key is not None and self.app_secret is not None and self.oauth2_refresh_token is not None:
            app_key = self.app_key
            app_secret = self.app_secret
            oauth2_refresh_token = self.oauth2_refresh_token
            oauth2_access_token = None
            auth_status = 'permanent'
        # temporary access
        elif self.oauth2_access_token is not None:
            app_key = None
            app_secret = None
            oauth2_refresh_token = None
            oauth2_access_token = self.oauth2_access_token
            auth_status = 'temporary'
        # invalid access
        else:
            auth_status = 'failed'
            raise PermissionError('❌ Invalid Dropbox Auth token!')
        try:
            dbx = dropbox.Dropbox(
                app_key=app_key,
                app_secret=app_secret,
                oauth2_refresh_token=oauth2_refresh_token,
                oauth2_access_token=oauth2_access_token
                )
            print(f"\n🎉 Welcome to Dropbox with {auth_status} access!\n")
            return dbx, auth_status
        except dropbox.exceptions.AuthError as e:
            raise ConnectionError(f"❌ Error connecting to Dropbox with access token: {e}")

    def dropbox_list_files(self, path: str):
        """Return a Pandas dataframe of files and/or subfolders in a given Dropbox folder path in the Apps directory.

        **Hidden files (e.g., .env) are listed for permanent access only.

        Args:
            path (str): The path to the file in the Dropbox app directory, starting with '/Apps'.
        
        Example:
            dropbox_list_files("/Apps/appName/path/to/folder")
        
        Returns:
            Pandas DataFrame: a list of files and/or subfolders in the given Dropbox folder.
        """
        try:
            entries = self.dbx.files_list_folder(path).entries
            entries_list = []
            for entry in entries:
                if isinstance(entry, dropbox.files.FileMetadata):
                    # remove hidden files (e.g., .env) from temporary access
                    if self.auth_status != 'permanent' and entry.name.startswith("."):
                        continue
                    metadata = {
                        'entry_name': entry.name,
                        'path_display': entry.path_display,
                        'entry_type': 'file',
                        'client_modified': entry.client_modified,
                        'server_modified': entry.server_modified
                    }
                    entries_list.append(metadata)
                elif isinstance(entry, dropbox.files.FolderMetadata):
                    metadata = {
                        'entry_name': entry.name,
                        'path_display': entry.path_display,
                        'entry_type': 'folder',
                        'client_modified': None,
                        'server_modified': None
                    }
                    entries_list.append(metadata)
            if len(entries_list) > 0:
                df = pd.DataFrame.from_records(entries_list)
                df = df.sort_values(by='entry_name', ascending=True)
                df = df.reset_index(drop=True)
                df['client_modified'] = pd.to_datetime(df['client_modified'])
                df['server_modified'] = pd.to_datetime(df['server_modified'])
                return df
            else:
                return None
        except dropbox.exceptions.AuthError as e:
            raise ConnectionError(f"❌ Error connecting to Dropbox with access token: {e}")
        except Exception as e:
            raise SystemError(f"🚨 Error getting list of files from Dropbox: {e}")

    def dropbox_download_file(self, dropbox_file_path: str, local_file_path: str):
        """Download a file from Dropbox to the local machine.

        **Only permanent access has the permission to download hidden files (e.g., .env).

        Args:
            dropbox_file_path (str): The path to the file in the Dropbox app directory, starting with '/Apps'.
            local_file_path (str): The path to the file on local machine.
        
        Example:
            dropbox_download_file(
                dropbox_file_path="/Apps/appName/test.txt",
                local_file_path="C:\\Users\\username\\OneDrive\\Desktop\\test.txt"
                )

        Returns:
            metadata: The Dropbox file metadata.
            result: The downloaded file.
        """
        try:
            if self.auth_status != 'permanent' and Path(dropbox_file_path).name.startswith("."):
                raise PermissionError("❌ Only permanent access has the permission to download hidden files!")
            print(f"Downloading from: {dropbox_file_path}")
            local_file_path = Path(local_file_path)
            with open(local_file_path, 'wb') as f:
                metadata, result = self.dbx.files_download(path=dropbox_file_path)
                f.write(result.content)
                print(f"✨ Successfully download as: {local_file_path}")
        except dropbox.exceptions.AuthError as e:
            raise ConnectionError(f"❌ Error connecting to Dropbox with access token: {e}")
        except Exception as e:
            raise SystemError(f"🚨 Error downloading file from Dropbox: {e}")
        
    def dropbox_upload_file(self, local_file_path: str, dropbox_file_path: str, chunk_size=4*1024*1024):
        """Upload a file from the local machine to a path in the Dropbox app directory. 
        The chunk size of files cannot exceed 4 * 1024 * 1024.

        **This function is available to permanent access only.
        
        Args:
            local_file_path (str): The path to the local file.
            dropbox_file_path (str): The path to the file in the Dropbox app directory.
            chunk_size (int): The file size of the local file.

        Example:
            dropbox_upload_file(
                'C:\\Users\\username\\OneDrive\\Desktop\\test.csv', 
                '/Apps/appName/test.csv'
                )

        Returns:
            metadata: The Dropbox file metadata.
        """
        try:
            if self.auth_status != 'permanent':
                raise PermissionError("❌ Only permanent access has the permission to upload files!")
            local_file_path = Path(local_file_path)
            print(f"Uploading from: {local_file_path}")
            with local_file_path.open("rb") as f:
                file_size = os.path.getsize(local_file_path)
                if file_size > chunk_size:
                    raise OverflowError("🚨 Error uploading large file to Dropbox!")
                metadata = self.dbx.files_upload(f.read(), dropbox_file_path, mode=dropbox.files.WriteMode("overwrite"))
                print(f"✨ Successfully upload to: {dropbox_file_path}")
                return metadata
        except dropbox.exceptions.AuthError as e:
            raise ConnectionError(f"❌ Error connecting to Dropbox with access token: {e}")
        except Exception as e:
            raise SystemError(f"🚨 Error uploading file to Dropbox: {e}")

    def dropbox_upload_large_file(self, local_file_path, dropbox_file_path, chunk_size=4*1024*1024):
        """Upload a large file from the local machine to a path in the Dropbox app directory. 

        **This function is available to permanent access only.
        
        Args:
            local_file_path (str): The path to the local file.
            dropbox_file_path (str): The path to the file in the Dropbox app directory.
            chunk_size (int): The file size of the local file.

        Example:
            dropbox_upload_file(
                'C:\\Users\\username\\OneDrive\\Desktop\\test.csv', 
                '/Apps/appName/test.csv'
                )

        Returns:
            metadata: The Dropbox file metadata.
        """
        try:
            if self.auth_status != 'permanent':
                raise PermissionError("❌ Only permanent access has the permission to upload files!")
            with open(local_file_path, "rb") as f:
                print(f"Uploading from: {local_file_path}")
                file_size = os.path.getsize(local_file_path)
                if file_size <= chunk_size:
                    metadata = self.dbx.files_upload(f.read(), dropbox_file_path, mode=dropbox.files.WriteMode("overwrite"))
                    print(f"✨ Successfully upload to: {dropbox_file_path}")
                    return metadata
                else:
                    with tqdm(total=file_size, desc="Uploading") as pbar:
                        upload_session_start_result = self.dbx.files_upload_session_start(f.read(chunk_size))
                        pbar.update(chunk_size)
                        cursor = dropbox.files.UploadSessionCursor(
                            session_id=upload_session_start_result.session_id, 
                            offset=f.tell()
                            )
                        commit = dropbox.files.CommitInfo(path=dropbox_file_path)
                        while f.tell() < file_size:
                            if (file_size - f.tell()) <= chunk_size:
                                metadata = self.dbx.files_upload_session_finish(f.read(chunk_size), cursor, commit)
                            else:
                                self.dbx.files_upload_session_append(
                                    f.read(chunk_size), 
                                    cursor.session_id, 
                                    cursor.offset
                                    )
                                cursor.offset = f.tell()
                            pbar.update(chunk_size)
                    print(f"✨ Successfully upload to: {dropbox_file_path}")
                    return metadata
        except dropbox.exceptions.AuthError as e:
            raise ConnectionError(f"❌ Error connecting to Dropbox with access token: {e}")
        except Exception as e:
            raise SystemError(f"🚨 Error uploading file to Dropbox: {e}")
        
    def dropbox_get_share_link(self, dropbox_file_path: str):
        """Get a shared link for a Dropbox file path.

        **This function is available to permanent access only.

        Args:
            dropbox_file_path (str): The path to the file in the Dropbox app directory.
        
        Example: 
            dropbox_get_link("/Apps/appName/test.txt")

        Returns:
            link: The shared link.
        """
        try:
            if self.auth_status != 'permanent':
                raise PermissionError("❌ Only permanent access has the permission to share files!")
            print(f"Sharing file: {dropbox_file_path}")
            shared_link_metadata = self.dbx.sharing_create_shared_link_with_settings(dropbox_file_path)
            shared_link = shared_link_metadata.url
            return shared_link.replace('?dl=0', '?dl=1')
        except dropbox.exceptions.AuthError as e:
            raise ConnectionError(f"❌ Error connecting to Dropbox with access token: {e}")
        except dropbox.exceptions.ApiError as exception:
            if exception.error.is_shared_link_already_exists():
                shared_link_metadata = self.dbx.sharing_get_shared_links(dropbox_file_path)
                shared_link = shared_link_metadata.links[0].url
                return shared_link.replace('?dl=0', '?dl=1')
        except exception as e:
            raise SystemError(f"🚨 Error accessing file in Dropbox: {e}")

    def dropbox_delete_file(self, dropbox_file_path: str):
        """Delete the file or folder at a given path from Dropbox. 
        If the path is a folder, all its contents will be deleted too.

        **This function is available to permanent access only.

        Args:
            dropbox_file_path (str): The path to the file in the Dropbox app directory.
        
        Example:
            dropbox_delete_file("/Apps/appName/test.txt")
        
        Returns:
            metadata: The Dropbox file metadata.
        """
        try:
            if self.auth_status != 'permanent':
                raise PermissionError("❌ Only permanent access has the permission to delete files!")
            if re.search(r'\.[a-z]+$', dropbox_file_path) is not None:
                print(f"Deleting file: {dropbox_file_path}")
            else:
                dropbox_file_path = re.sub(r'^(/.+)/$', r'\1', dropbox_file_path)
                print(f"Deleting folder: {dropbox_file_path}")
            metadata = self.dbx.files_delete_v2(dropbox_file_path)
            print(f"✨ Successfully deleted: {dropbox_file_path}")
            return metadata
        except dropbox.exceptions.AuthError as e:
            raise ConnectionError(f"❌ Error connecting to Dropbox with access token: {e}")
        except Exception as e:
            raise SyntaxError(f"🚨 Error deleting file from Dropbox: {e}")



if __name__ == "__main__":
    
    from dotenv import load_dotenv
    load_dotenv()
    DROPBOX_APP_KEY = os.getenv("DROPBOX_APP_KEY")
    DROPBOX_APP_SECRET = os.getenv("DROPBOX_APP_SECRET")
    DROPBOX_OAUTH2_REFRESH_TOKEN = os.getenv("DROPBOX_OAUTH2_REFRESH_TOKEN")
    DROPBOX_ACCESS_TOKEN = os.getenv("DROPBOX_ACCESS_TOKEN")

    dbx_client = DropboxFileManager(
        app_key=DROPBOX_APP_KEY,
        app_secret=DROPBOX_APP_SECRET,
        oauth2_refresh_token=DROPBOX_OAUTH2_REFRESH_TOKEN,
        oauth2_access_token=DROPBOX_ACCESS_TOKEN
        )

    file_list = dbx_client.dropbox_list_files(path='/Apps/earnings-call-audio/')
    print(file_list)


