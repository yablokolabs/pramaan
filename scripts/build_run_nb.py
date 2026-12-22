"""Builds kaggle/pramaan_run.ipynb: regenerates the stress set on Kaggle, reads every page with Patram 1.5
(JSON pass, Markdown pass, cropped re-read, injection scan), and does the same for the CORD v2 test split.
Readings are written as JSON per page to /kaggle/working/readings, with timings, so a re-run resumes.

usage: python scripts/build_run_nb.py --cases 0:180 --cord 0:100 --backend hf
"""
import argparse, json, pathlib
ap = argparse.ArgumentParser()
ap.add_argument("--cases", default="0:60")
ap.add_argument("--n", type=int, default=120)
ap.add_argument("--cord", default="0:100")
ap.add_argument("--backend", default="hf", choices=["hf", "vllm"])
ap.add_argument("--name", default="pramaan_run")
a = ap.parse_args()
root = pathlib.Path(__file__).resolve().parents[1]
cells = []
def code(src): cells.append({"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": src})
code("!pip -q install 'transformers==4.57.6' accelerate einops huggingface_hub datasets 2>&1 | tail -2\n!nvidia-smi --query-gpu=name,memory.total --format=csv")
files = ["pramaan/__init__.py", "pramaan/tax.py", "pramaan/synth.py", "pramaan/stress.py", "pramaan/schema.py",
         "pramaan/backends.py", "pramaan/mdparse.py", "pramaan/reader.py", "pramaan/rules.py", "pramaan/receipts.py",
         "scripts/make_dataset.py"]
for f in files:
    src = (root / f).read_text()
    code(f"import os; os.makedirs('{pathlib.Path(f).parent}', exist_ok=True)\nopen('{f}','w').write({src!r})")
code(f"!python scripts/make_dataset.py --n {a.n} --out data/stress --seed 7 && ls data/stress | wc -l")
code("""import os, time, json
from kaggle_secrets import UserSecretsClient
os.environ['HF_TOKEN'] = UserSecretsClient().get_secret('HF_TOKEN')
from huggingface_hub import snapshot_download
path = snapshot_download('bharatgenai/Patram1.5-7B', token=os.environ['HF_TOKEN'])
from pramaan.backends import PatramHF
b = PatramHF(path, token=os.environ['HF_TOKEN'], dtype='float16')
from pramaan.reader import PatramReader
R = PatramReader(b)
print('model ready')""")
lo, hi = a.cases.split(":")
code(f"""from pathlib import Path
from PIL import Image
from pramaan.schema import PAGES
out = Path('/kaggle/working/readings'); out.mkdir(parents=True, exist_ok=True)
idx = json.load(open('data/stress/index.json'))[{lo}:{hi}]
T0 = time.time()
for k, it in enumerate(idx):
    cid = it['case_id']; truth = json.load(open(f'data/stress/{{cid}}/truth.json'))
    for page in PAGES:
        if page == 'cord': continue
        dst = out / cid / f'{{page}}.json'
        if dst.exists(): continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        img = Image.open(f'data/stress/{{cid}}/{{page}}.png').convert('RGB')
        t = time.time()
        r = R.read_page(img, page, truth['pages'][page]['sections'])
        r['seconds'] = round(time.time() - t, 2)
        dst.write_text(json.dumps(r))
    (out / cid / 'truth.json').write_text(json.dumps(truth))
    print(k, cid, it['stress'], round(time.time() - T0), 's', flush=True)
print('stress done', round(time.time() - T0))""")
clo, chi = a.cord.split(":")
code(f"""from datasets import load_dataset
from pramaan.receipts import cord_truth, md_extract
from pramaan.reader import schema_prompt, parse_json, injection_prompt
from pramaan.mdparse import MD_PROMPT
from pramaan.schema import normalise, PAGES
ds = load_dataset('naver-clova-ix/cord-v2', split='test')
cout = Path('/kaggle/working/readings_cord'); cout.mkdir(parents=True, exist_ok=True)
T0 = time.time()
for i in range({clo}, min({chi}, len(ds))):
    dst = cout / f'{{i:04d}}.json'
    if dst.exists(): continue
    img = ds[i]['image'].convert('RGB')
    if max(img.size) > 1600:
        s = 1600 / max(img.size); img = img.resize((int(img.width*s), int(img.height*s)))
    t = time.time()
    a1 = b.ask(img, schema_prompt('cord', list(PAGES['cord'])))
    js = parse_json(a1.text)
    a2 = b.ask(img, MD_PROMPT)
    md = md_extract(a2.text)
    fields = {{f: {{'schema': normalise('amount', js.get(f)), 'schema_prob': a1.min_prob, 'qa': md.get(f), 'crop': None}} for f in PAGES['cord']}}
    rec = {{'fields': fields, 'markdown': a2.text, 'injection_text': '', 'truth': cord_truth(ds[i]['ground_truth']),
           'seconds': round(time.time() - t, 2)}}
    dst.write_text(json.dumps(rec))
    if i % 10 == 0: print(i, round(time.time() - T0), flush=True)
print('cord done', round(time.time() - T0))""")
code("""# merge this run's readings with any earlier run attached as input, into ONE json file (easy to download)
import glob, json, os
from collections import defaultdict
allr = {'cases': {}, 'cord': {}}
roots = glob.glob('/kaggle/input/**/readings', recursive=True) + ['/kaggle/working/readings']
for root in roots:
    for cdir in sorted(glob.glob(root + '/case_*')):
        cid = os.path.basename(cdir); rec = allr['cases'].setdefault(cid, {})
        for f in glob.glob(cdir + '/*.json'):
            rec[os.path.basename(f)[:-5]] = json.load(open(f))
for root in glob.glob('/kaggle/input/**/readings_cord', recursive=True) + ['/kaggle/working/readings_cord']:
    for f in sorted(glob.glob(root + '/*.json')):
        allr['cord'][os.path.basename(f)[:-5]] = json.load(open(f))
json.dump(allr, open('/kaggle/working/readings_all.json', 'w'))
print('cases', len(allr['cases']), 'complete', sum(len(v) == 4 for v in allr['cases'].values()), 'cord', len(allr['cord']))
# quick look: share of fields each first read got right, per stress kind
from pramaan.schema import PAGES, matches
acc = defaultdict(lambda: [0, 0, 0])
secs = []
for cid, rec in allr['cases'].items():
    t = rec.get('truth')
    if not t: continue
    for page in ('form16_part_a', 'form16_part_b', 'ais'):
        r = rec.get(page)
        if not r: continue
        secs.append(r.get('seconds', 0))
        for f, x in r['fields'].items():
            k = acc[t['stress']]; k[2] += 1
            k[0] += matches(PAGES[page][f][0], x.get('schema'), t['fields'][page][f])
            k[1] += matches(PAGES[page][f][0], x.get('qa'), t['fields'][page][f])
for k, (a, b, n) in sorted(acc.items()):
    print(f'{k:16s} json {a/n:.3f}  markdown {b/n:.3f}  fields {n}')
print('mean seconds per page', round(sum(secs) / max(len(secs), 1), 1))""")
code("!cd /kaggle/working && rm -rf pramaan scripts data readings.zip; ls -la /kaggle/working")
nb = {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"}}, "nbformat": 4, "nbformat_minor": 5}
(root / "kaggle" / f"{a.name}.ipynb").write_text(json.dumps(nb, indent=1))
print("ok", a.name)
