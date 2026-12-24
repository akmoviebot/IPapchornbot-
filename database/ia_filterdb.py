import re
import base64
from struct import pack
from pyrogram.file_id import FileId
from pymongo.errors import DuplicateKeyError
from umongo import Instance, Document, fields
from motor.motor_asyncio import AsyncIOMotorClient
from marshmallow.exceptions import ValidationError
from info import DATABASE_URI, DATABASE_NAME, COLLECTION_NAME, MAX_BTN, SECOND_DATABASE_URI, SECOND_DATABASE_NAME

client = AsyncIOMotorClient(DATABASE_URI)
mydb = client[DATABASE_NAME]
instance = Instance.from_db(mydb)


@instance.register
class Media(Document):
    file_id = fields.StrField(attribute='_id')
    file_ref = fields.StrField(allow_none=True)
    file_name = fields.StrField(required=True)
    file_size = fields.IntField(required=True)
    mime_type = fields.StrField(allow_none=True)
    caption = fields.StrField(allow_none=True)
    file_type = fields.StrField(allow_none=True)

    class Meta:
        indexes = ('$file_name', )
        collection_name = COLLECTION_NAME


if SECOND_DATABASE_URI:
    client2 = AsyncIOMotorClient(SECOND_DATABASE_URI)
    mydb2 = client2[SECOND_DATABASE_NAME or DATABASE_NAME]
    instance2 = Instance.from_db(mydb2)

    @instance2.register
    class Media2(Document):
        file_id = fields.StrField(attribute='_id')
        file_ref = fields.StrField(allow_none=True)
        file_name = fields.StrField(required=True)
        file_size = fields.IntField(required=True)
        mime_type = fields.StrField(allow_none=True)
        caption = fields.StrField(allow_none=True)
        file_type = fields.StrField(allow_none=True)

        class Meta:
            indexes = ('$file_name', )
            collection_name = COLLECTION_NAME
else:
    client2 = None
    mydb2 = None
    Media2 = None


async def ensure_all_indexes():
    try:
        await Media.ensure_indexes()
    except Exception as e:
        print(f"DB1 index warning: {e}")
    if Media2 is not None:
        try:
            await Media2.ensure_indexes()
        except Exception as e:
            print(f"DB2 index warning: {e}")


async def get_files_db_size():
    size = (await mydb.command("dbstats"))['dataSize']
    if mydb2 is not None:
        try:
            size += (await mydb2.command("dbstats"))['dataSize']
        except Exception:
            pass
    return size


async def get_total_files_count():
    total = await Media.count_documents()
    if Media2 is not None:
        try:
            total += await Media2.count_documents()
        except Exception:
            pass
    return total


async def save_file(media):
    """Save file in DB2 if configured (keeping DB1 safe), else DB1"""
    file_id, file_ref = unpack_new_file_id(media.file_id)
    file_name = re.sub(r"(_|\-|\.|\+)", " ", str(media.file_name))

    if Media2 is not None:
        try:
            exists_in_db1 = await Media.find_one({'file_id': file_id})
            if exists_in_db1:
                print(f'{getattr(media, "file_name", "NO_FILE")} is already saved in DB1')
                return 'dup'
        except Exception:
            pass

    TargetModel = Media2 if Media2 is not None else Media
    try:
        file = TargetModel(
            file_id=file_id,
            file_ref=file_ref,
            file_name=file_name,
            file_size=media.file_size,
            mime_type=media.mime_type,
            caption=media.caption.html if media.caption else None,
            file_type=media.mime_type.split('/')[0]
        )
    except ValidationError:
        print('Error occurred while saving file in database')
        return 'err'

    try:
        await file.commit()
    except DuplicateKeyError:
        print(f'{getattr(media, "file_name", "NO_FILE")} is already saved in database')
        return 'dup'
    except Exception as e:
        print(f'Error saving file: {e}')
        return 'err'

    print(f'{getattr(media, "file_name", "NO_FILE")} is saved to database')
    return 'suc'


def _build_regex(query):
    query = query.strip()
    if not query:
        raw_pattern = '.'
    elif ' ' not in query:
        raw_pattern = r'(\b|[\.\+\-_])' + query + r'(\b|[\.\+\-_])'
    else:
        raw_pattern = query.replace(' ', r'.*[\s\.\+\-_]')
    try:
        return re.compile(raw_pattern, flags=re.IGNORECASE)
    except Exception:
        return query


async def get_search_results(query, max_results=MAX_BTN, offset=0, lang=None):
    regex = _build_regex(query)
    flt = {'file_name': regex}

    if lang:
        all_files = []
        if Media2 is not None:
            c2 = Media2.find(flt).sort('$natural', -1)
            all_files.extend([f async for f in c2 if lang in f.file_name.lower()])
        c1 = Media.find(flt).sort('$natural', -1)
        all_files.extend([f async for f in c1 if lang in f.file_name.lower()])
        files = all_files[offset:][:max_results]
        total_results = len(all_files)
        next_offset = offset + max_results
        if next_offset >= total_results:
            next_offset = ''
        return files, next_offset, total_results

    total1 = await Media.count_documents(flt)
    total2 = await Media2.count_documents(flt) if Media2 is not None else 0
    total_results = total1 + total2

    files = []
    if Media2 is not None and offset < total2:
        c2 = Media2.find(flt).sort('$natural', -1).skip(offset).limit(max_results)
        files = await c2.to_list(length=max_results)
        if len(files) < max_results and total1 > 0:
            need = max_results - len(files)
            c1 = Media.find(flt).sort('$natural', -1).skip(0).limit(need)
            files.extend(await c1.to_list(length=need))
    else:
        off1 = max(0, offset - total2)
        c1 = Media.find(flt).sort('$natural', -1).skip(off1).limit(max_results)
        files = await c1.to_list(length=max_results)

    next_offset = offset + max_results
    if next_offset >= total_results:
        next_offset = ''
    return files, next_offset, total_results


async def get_bad_files(query, file_type=None, offset=0, filter=False):
    regex = _build_regex(query)
    flt = {'file_name': regex}
    if file_type:
        flt['file_type'] = file_type

    files = []
    total = 0
    if Media2 is not None:
        t2 = await Media2.count_documents(flt)
        c2 = Media2.find(flt).sort('$natural', -1)
        files.extend(await c2.to_list(length=t2))
        total += t2
    t1 = await Media.count_documents(flt)
    c1 = Media.find(flt).sort('$natural', -1)
    files.extend(await c1.to_list(length=t1))
    total += t1
    return files, total


async def get_file_details(query):
    flt = {'file_id': query}
    if Media2 is not None:
        res2 = await Media2.find(flt).to_list(length=1)
        if res2:
            return res2
    return await Media.find(flt).to_list(length=1)


async def delete_file_by_id(file_id):
    deleted = 0
    if Media2 is not None:
        try:
            r2 = await Media2.collection.delete_one({'_id': file_id})
            deleted += r2.deleted_count
        except Exception:
            pass
    try:
        r1 = await Media.collection.delete_one({'_id': file_id})
        deleted += r1.deleted_count
    except Exception:
        pass
    return deleted


async def delete_files_by_filter(flt):
    deleted = 0
    if Media2 is not None:
        try:
            r2 = await Media2.collection.delete_many(flt)
            deleted += r2.deleted_count
        except Exception:
            pass
    try:
        r1 = await Media.collection.delete_many(flt)
        deleted += r1.deleted_count
    except Exception:
        pass
    return deleted


async def drop_all_media():
    if Media2 is not None:
        try:
            await Media2.collection.drop()
        except Exception:
            pass
    try:
        await Media.collection.drop()
    except Exception:
        pass


def encode_file_id(s: bytes) -> str:
    r = b""
    n = 0
    for i in s + bytes([22]) + bytes([4]):
        if i == 0:
            n += 1
        else:
            if n:
                r += b"\x00" + bytes([n])
                n = 0
            r += bytes([i])
    return base64.urlsafe_b64encode(r).decode().rstrip("=")


def encode_file_ref(file_ref: bytes) -> str:
    return base64.urlsafe_b64encode(file_ref).decode().rstrip("=")


def unpack_new_file_id(new_file_id):
    """Return file_id, file_ref"""
    decoded = FileId.decode(new_file_id)
    file_id = encode_file_id(
        pack(
            "<iiqq",
            int(decoded.file_type),
            decoded.dc_id,
            decoded.media_id,
            decoded.access_hash
        )
    )
    file_ref = encode_file_ref(decoded.file_reference)
    return file_id, file_ref
