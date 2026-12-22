"""Smoke test 2: compare prompt variants and the Markdown pass on a few pages, print Patram's own OCR 3.0 / abstention examples."""
import json, pathlib
root = pathlib.Path(__file__).resolve().parents[1]
cells = []
def code(src): cells.append({"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": src})
code("!pip -q install 'transformers==4.57.6' accelerate einops huggingface_hub 2>&1 | tail -1")
for f in ["pramaan/__init__.py", "pramaan/tax.py", "pramaan/synth.py", "pramaan/stress.py", "pramaan/schema.py",
          "pramaan/backends.py", "pramaan/mdparse.py", "pramaan/reader.py"]:
    code(f"import os; os.makedirs('pramaan', exist_ok=True)\nopen('{f}','w').write({(root / f).read_text()!r})")
code("""import os, time, json, random
from kaggle_secrets import UserSecretsClient
os.environ['HF_TOKEN'] = UserSecretsClient().get_secret('HF_TOKEN')
from huggingface_hub import snapshot_download
path = snapshot_download('bharatgenai/Patram1.5-7B', token=os.environ['HF_TOKEN'])
src = open(os.path.join(path,'examples','hf_examples.py')).read()
i = src.find('OCR 3.0', 3000); print(src[i-200:i+7000])""")
code("""from pramaan.backends import PatramHF
b = PatramHF(path, token=os.environ['HF_TOKEN'], dtype='float16')
from pramaan.synth import make_case, write_case
from pramaan import stress
from pramaan.reader import schema_prompt, parse_json
from pramaan.mdparse import MD_PROMPT, extract
from pramaan.schema import PAGES, normalise, matches
from pathlib import Path
from PIL import Image
rng = random.Random(11)
res = []
for cid, kind in [('s0','clean'), ('s1','blur'), ('s2','injection')]:
    c = make_case(rng, cid); meta = write_case(c, Path(cid))
    for page in ['form16_part_a', 'form16_part_b', 'ais']:
        img, note = stress.apply(Image.open(f'{cid}/{page}.png').convert('RGB'), kind, rng, meta['pages'][page]['boxes'])
        gt = meta['fields'][page]; fields = list(PAGES[page])
        row = {'case': cid, 'kind': kind, 'page': page}
        for var in ['kv', 'old']:
            t = time.time(); a = b.ask(img, schema_prompt(page, fields, var)); js = parse_json(a.text)
            ok = sum(matches(PAGES[page][f][0], normalise(PAGES[page][f][0], js.get(f)), gt[f]) for f in fields)
            row[var] = f'{ok}/{len(fields)} in {time.time()-t:.0f}s'
            if var == 'kv': print(cid, page, a.text[:600])
        t = time.time(); m = b.ask(img, MD_PROMPT); ex = extract(page, m.text)
        ok = sum(matches(PAGES[page][f][0], ex.get(f), gt[f]) for f in fields)
        row['md'] = f'{ok}/{len(fields)} in {time.time()-t:.0f}s'
        print(m.text[:1500]); print('ROW', row, flush=True); res.append(row)
print(json.dumps(res, indent=1))""")
nb = {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"}}, "nbformat": 4, "nbformat_minor": 5}
(root / "kaggle" / "pramaan_smoke2.ipynb").write_text(json.dumps(nb, indent=1)); print("ok")
