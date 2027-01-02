# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Downloads the firmware from where its authors put it, and only takes exactly the files listed here."""
import hashlib, io, os, struct, urllib.request, zipfile, zlib

BOREALIS = ('https://github.com/Nyabsi/Borealis/releases/download/1.0.0/borealis-20261229-4b2b8f5.zip',
            '560785a333f28bd2f619fcbba9244f6c572fcad5f06d281b53a2fc6f9a52f70b')
AURORA = ('https://github.com/Nyabsi/Aurora/releases/download/1.0.0/aurora-1.0.0.zip',
          'b1e7720748cbdce9e5f665eeeca511a8c1116e978a1bf7a6a0b9d3864eeb2aaf')
VIVE_2018 = ('https://raw.githubusercontent.com/ZuwaiiVR/LighthouseTrackerDumps/3013ba4d52911884ea0df4bf423f1f91f64e9951/2PYV200/atsamg55j19_1541806442.bin',
             'd7b5936d7f1fd70303bfa123460c4a0a2a079c126774b40a251ac48c8d0360cd')
DUMPS = 'https://raw.githubusercontent.com/Nyabsi/lighthouse_flash_dumps/25c84e23d691dc3846565a175aa8ecee6bbe1fcd/Valve%20Index%20Controller%20Left/firmware/'
INDEX_APP = (DUMPS + 'index_controller_application_v1693638519.fw', 'ed5b7a3d2763a894a995a6bfad3cbdae7eb0b7cc506c3b41b30487afce90d1f0')
INDEX_FPGA = (DUMPS + 'index_controller_fpga.fw', '281a2a5c702fae250fdaf6adc6a2bb5bf806c02522f2e237218f41cffbe275c9')
OURS = 'borealis-20261229-4b2b8f5-%s.fw'

# board: {what: [(target, download, how to get the file out of it, name)]}, the FPGA's first
SETS = {
    'vive_tracker': {
        'borealis': [('ice40', AURORA, 'zip', 'ice40cm_hdk_20181219v2_26.fw'), ('application', BOREALIS, 'zip', OURS % 'vive_tracker')],
        'original': [('ice40', VIVE_2018, ('packed', 0x44000, 69613, 3), 'vive_tracker_original_fpga.fw'),
                     ('application', VIVE_2018, ('raw', 0x12000, 190052, 2), 'vive_tracker_original_application.fw')],
    },
    'vive_tracker_ver3': {
        'borealis': [('ice40', AURORA, 'zip', 'aurora-vive3.fw'), ('application', BOREALIS, 'zip', OURS % 'vive_tracker_ver3')],
    },
    'index_controller': {
        'borealis': [('ice40', AURORA, 'zip', 'aurora-index.fw'), ('application', BOREALIS, 'zip', OURS % 'index_controller')],
        'original': [('ice40', INDEX_FPGA, 'file', 'index_controller_fpga.fw'), ('application', INDEX_APP, 'file', 'index_controller_application_v1693638519.fw')],
    },
}


class SourceError(Exception):
    pass


def download(source, folder):
    url, sha = source
    path = os.path.join(folder, sha[:16])
    try:
        with open(path, 'rb') as f:
            data = f.read()
        if hashlib.sha256(data).hexdigest() == sha:
            return data
    except OSError:
        pass
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'borealis-flasher'}), timeout=30) as r:
            data = r.read(4 << 20)
    except OSError as e:
        raise SourceError('Could not download the firmware (%s). Check the internet connection.' % e)
    if hashlib.sha256(data).hexdigest() != sha:
        raise SourceError('The download is not the expected file, so it is not used.')
    with open(path, 'wb') as f:
        f.write(data)
    return data


def package(payload, target):
    f = struct.pack('<5I20s12sI', 0xC0DEA1DE, target, len(payload), zlib.crc32(payload), 0, b'Unknown', b'Unknown', 0)
    return payload + f[:52] + struct.pack('<I', zlib.crc32(f))


def take(data, how, name):
    """every download was checked as a whole, so what is inside it is right too"""
    if how == 'file':
        return data
    if how == 'zip':
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            inside = [n for n in z.namelist() if n.rsplit('/', 1)[-1] == name]
            if len(inside) != 1:
                raise SourceError(name + ' is not in the download')
            return z.read(inside[0])
    kind, at, size, target = how
    part = data[at:at + size]
    return package(part if kind == 'packed' else zlib.compress(part, 9), target)


def get(board, what, folder):
    """[(target, path)] ready to flash, the FPGA's first"""
    os.makedirs(folder, exist_ok=True)
    out = []
    for target, source, how, name in SETS[board][what]:
        path = os.path.join(folder, name)
        data = take(download(source, folder), how, name)
        with open(path, 'wb') as f:
            f.write(data)
        out.append((target, path))
    return out
