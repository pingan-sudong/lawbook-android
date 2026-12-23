#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""统一派生多产物：web/index.html 是唯一主源码，其余副本一律只读派生。

参考法答网经验「产物只读，源码唯一」：所有功能改动只改 web/index.html，
再运行本脚本一次性派生到 Pages 根目录、APK assets、工作区交付目录，
并校验三处版本标记（build.gradle / 内联 APP_VERSION / version.json）一致。

用法：
  python3 tools/build_all.py          # 校验 + 派生
  python3 tools/build_all.py --check  # 只校验，不写文件
"""
import hashlib
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, 'web')
ANDROID_ASSETS = os.path.join(os.path.dirname(ROOT), 'android', 'app', 'src', 'main', 'assets')
WORKSPACE = '/workspace/中国法律手册APP'
MASTER = os.path.join(WEB, 'index.html')


def md5_file(path):
    h = hashlib.md5()
    with io.open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def check_versions():
    s = io.open(MASTER, encoding='utf-8').read()
    m = re.search(r"APP_VERSION='([^']+)',\s*APP_VERSION_CODE=(\d+)", s)
    if not m:
        raise RuntimeError('web/index.html 未找到 APP_VERSION / APP_VERSION_CODE 内联标记')
    web_ver, web_code = m.group(1), int(m.group(2))

    gradle = io.open(os.path.join(os.path.dirname(ROOT), 'android', 'app', 'build.gradle'),
                     encoding='utf-8').read()
    gm = re.search(r"versionCode\s+(\d+)\s*\n\s*versionName\s+'([^']+)'", gradle)
    if not gm:
        raise RuntimeError('build.gradle 未找到 versionCode / versionName')
    apk_code, apk_ver = int(gm.group(1)), gm.group(2)

    vj = json.loads(io.open(os.path.join(WEB, 'version.json'), encoding='utf-8').read())
    json_code, json_ver = int(vj.get('versionCode', 0)), str(vj.get('versionName', ''))
    if not vj.get('apkUrl'):
        raise RuntimeError('web/version.json 缺少 apkUrl')

    trio = {'网页内联': (web_ver, web_code), 'build.gradle': (apk_ver, apk_code),
            'version.json': (json_ver, json_code)}
    if len(set(trio.values())) != 1:
        raise RuntimeError('三处版本标记不一致，禁止派生：' + json.dumps(trio, ensure_ascii=False))
    print('版本三处一致：v%s (versionCode %d)' % (web_ver, web_code))
    return web_ver, web_code


def copy_if_diff(src, dst):
    if not os.path.exists(src):
        print('  [跳过] 源不存在:', src)
        return False
    if os.path.exists(dst) and md5_file(src) == md5_file(dst):
        return False
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with io.open(src, 'rb') as fi, io.open(dst, 'wb') as fo:
        fo.write(fi.read())
    print('  [派生] %s -> %s' % (os.path.relpath(src, ROOT), dst))
    return True


def main():
    check_only = '--check' in sys.argv
    check_versions()
    html_targets = [
        os.path.join(ROOT, 'index.html'),
        os.path.join(ANDROID_ASSETS, 'index.html'),
        os.path.join(WORKSPACE, 'index.html'),
        os.path.join(WORKSPACE, '中国法律手册-WebView版.html'),
    ]
    data_targets = [
        ('version.json', os.path.join(ROOT, 'version.json')),
        ('custom-delta.json', os.path.join(ROOT, 'custom-delta.json')),
        ('custom-sources-status.json', os.path.join(ROOT, 'custom-sources-status.json')),
        (os.path.join('data', 'laws.json'), os.path.join(ROOT, 'data', 'laws.json')),
        (os.path.join('data', 'revision.json'), os.path.join(ROOT, 'data', 'revision.json')),
        (os.path.join('data', 'sync.json'), os.path.join(ROOT, 'data', 'sync.json')),
        (os.path.join('data', 'url-map.json'), os.path.join(ROOT, 'data', 'url-map.json')),
        ('revision-extra.json', os.path.join(ROOT, 'revision-extra.json')),
    ]
    if check_only:
        print('--check 模式：只校验，不写文件')
        return 0
    changed = 0
    for dst in html_targets:
        changed += copy_if_diff(MASTER, dst)
    for rel, dst in data_targets:
        changed += copy_if_diff(os.path.join(WEB, rel), dst)
    for rel, dst in data_targets:
        changed += copy_if_diff(os.path.join(WEB, rel), os.path.join(WORKSPACE, rel))
    # 校验所有 HTML 副本完全一致
    sums = {p: md5_file(p) for p in [MASTER] + html_targets if os.path.exists(p)}
    if len(set(sums.values())) != 1:
        raise RuntimeError('HTML 副本 MD5 不一致：' + json.dumps(sums, ensure_ascii=False))
    print('派生完成：%d 个文件有更新，全部 HTML 副本 MD5 一致 (%s)' %
          (changed, list(sums.values())[0]))
    return 0


if __name__ == '__main__':
    sys.exit(main())
