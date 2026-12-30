"""DCC recording metadata parser; timestamps retain DVR protocol time."""
from dataclasses import dataclass
import struct
import xml.etree.ElementTree as ET
H=struct.Struct('<8I')
MAGIC=0x55AA5A5A
@dataclass(frozen=True)
class Recording:
    file_name:str
    size:int
    start_time:int
    stop_time:int
    type:int

def parse_result(body):
    node=ET.fromstring(body.rstrip(b'\0')).find('Header/file_recordset')
    if node is None: raise ValueError('file_recordset fehlt')
    count=int(node.attrib['count'])
    if count!=len(node): raise ValueError('count stimmt nicht')
    result=[]
    for i,n in enumerate(node):
        if n.tag!=f'id{i}': raise ValueError('Unerwarteter Eintrag')
        a=n.attrib
        r=Recording(a['file_name'],int(a['size']),int(a['start_time']),int(a['stop_time']),int(a['type']))
        if not r.file_name or r.size<0 or r.stop_time<r.start_time: raise ValueError('Ungueltiger Eintrag')
        result.append(r)
    return result

def parse_packet(data):
    h=H.unpack_from(data)
    if h[0]!=MAGIC or h[2:4]!=(701,1) or len(data)!=32+h[7]: raise ValueError('Ungueltiges Paket')
    if h[6]: raise ValueError(f'DVR Status {h[6]}')
    return parse_result(data[32:])

def filter_recordings(rows,start,end):
    if start>=end: raise ValueError('Ungueltiger Zeitraum')
    unique={}
    for r in rows:
        if r.start_time<end and r.stop_time>start:
            unique[(r.file_name,r.start_time,r.stop_time)]=r
    return sorted(unique.values(),key=lambda r:(r.start_time,r.file_name))
