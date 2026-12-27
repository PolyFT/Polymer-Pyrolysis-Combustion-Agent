"""Local-only PPCA workbench. No remote assets, raw input retention or public bind."""
import argparse
import base64
import json
import re
import secrets
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED
from io import BytesIO

from orchestrator.agent import execute, save, demo, summary

LIMIT = 24 * 1024 * 1024


def run_request(data, history):
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        if data.get('demo') is True:
            if data.get('files'):
                raise ValueError('演示模式不能导入外部文件')
            files = demo(root)
        else:
            payload = data['files']
            if not isinstance(payload, list) or not 1 <= len(payload) <= 32:
                raise ValueError('请选择 1 至 32 个输入文件')
            for f in payload:
                name = f['name']
                if not re.fullmatch(r'[\w-][\w. -]{0,170}\.(?:json|csv|nc|cdf)', name, re.I):
                    raise ValueError('仅支持当前目录中的 JSON、CSV、CDF 或 NC 文件')
                with (root/name).open('xb') as dest:
                    dest.write(base64.b64decode(f['content'], validate=True))
            def optional(name):
                path = root/name
                return path if path.is_file() else None
            files = (optional('case.json'), optional('catalog.json'), optional('expanded.json'))
            if not files[1]:
                raise ValueError('缺少 catalog.json')
            for entry in files:
                if entry:
                    cfg = json.loads(entry.read_text(encoding='utf8'))
                    if not isinstance(cfg, dict):
                        raise ValueError('JSON 必须为对象')
                    if entry == files[0]:
                        for r in cfg['runs']:
                            if not re.fullmatch(r'[\w-][\w. -]{0,170}\.(?:csv|cdf|nc)', r['file'], re.I):
                                raise ValueError('采集文件必须在本次所选文件中')
                    elif any('file' in record for record in cfg['records']):
                        raise ValueError('网页只接受内含谱图的参考库')
        result = execute(data['question'], *files, budget=data.get('budget',1))
        key = secrets.token_hex(10)
        save(result, history/key)
        return dict(id=key, answer=summary(result), result=result)


def history_record(root, folder):
    """Only serve ordinary task files within the selected history directory."""
    path = folder / 'task.json'
    try:
        if (folder.is_symlink() or folder.parent != root or not folder.is_dir()
                or path.is_symlink() or not path.is_file()
                or path.resolve().parent != folder):
            return None
    except (OSError, RuntimeError):
        return None
    return path


class Handler(BaseHTTPRequestHandler):
    def address_ok(self):
        return self.headers.get('Host') == self.server.address

    def reply(self, status, content, mime='application/json'):
        self.send_response(status)
        self.send_header('Content-Type',mime)
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy', "default-src 'none'; script-src 'self'; "
                         "connect-src 'self'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header('Content-Length',str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self):
        if not self.address_ok():
            return self.send_error(403)
        if self.path in ('/', '/app.js'):
            file, mime = ('workbench.html','text/html') if self.path=='/' else ('workbench.js','text/javascript')
            return self.reply(200, Path(__file__).with_name(file).read_bytes(), mime+'; charset=utf-8')
        root = self.server.history
        if self.path=='/history':
            entries = sorted((d for d in root.iterdir() if re.fullmatch('[0-9a-f]{20}', d.name)
                              and history_record(root, d) is not None),
                             key=lambda d:d.stat().st_mtime, reverse=True)
            return self.reply(200, json.dumps([d.name for d in entries[:30]]).encode())
        match = re.fullmatch(r'/task/([0-9a-f]{20})(\.zip)?',self.path)
        if not match:
            return self.send_error(404)
        folder = root/match[1]
        record = history_record(root, folder)
        if record is None:
            return self.send_error(404)
        if match[2]:
            buf = BytesIO()
            with ZipFile(buf,'w',ZIP_DEFLATED) as archive:
                for name in ['answer.md','task.json']+[d+'/'+n for d in ['initial','final']
                                                       for n in ['profiles.csv','report.json','report.md']]:
                    p = folder/name
                    if p.is_file() and p.resolve().is_relative_to(folder):
                        archive.write(p,name)
            return self.reply(200,buf.getvalue(),'application/zip')
        try:
            result = json.loads(record.read_text(encoding='utf8'))
            content = json.dumps(dict(id=match[1],answer=summary(result),result=result),
                                 allow_nan=False).encode()
        except (OSError, ValueError, KeyError, TypeError, IndexError):
            return self.reply(422, json.dumps(dict(error='历史任务损坏或格式不受支持')).encode())
        self.reply(200, content)

    def do_POST(self):
        if (not self.address_ok() or self.path!='/run' or
                self.headers.get('Origin') != 'http://'+self.server.address or
                self.headers.get('Content-Type') != 'application/json'):
            return self.send_error(403)
        try:
            size = int(self.headers.get('Content-Length','0'))
            if not 0 < size <= LIMIT:
                raise ValueError('请求超过 24 MiB 或为空')
            data = json.loads(self.rfile.read(size))
            if not isinstance(data,dict) or not isinstance(data.get('question'),str):
                raise ValueError('invalid task')
            reply = run_request(data, self.server.history)
            self.reply(200,json.dumps(reply,allow_nan=False).encode())
        except ImportError:
            self.reply(422,json.dumps(dict(error='当前复查需要 PyMassSpec，请安装可选依赖后重试')).encode())
        except Exception as exc:
            self.reply(422,json.dumps(dict(error=str(exc)[:250] or '请核查输入文件')).encode())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=int,default=8765)
    parser.add_argument('--history',type=Path,default=Path('local_data/ppca-history'))
    args = parser.parse_args()
    args.history.mkdir(parents=True,exist_ok=True)
    with HTTPServer(('127.0.0.1',args.port),Handler) as http:
        http.history = args.history.resolve()
        http.address = '127.0.0.1:'+str(http.server_port)
        print('http://'+http.address,flush=True)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__=='__main__':
    main()
