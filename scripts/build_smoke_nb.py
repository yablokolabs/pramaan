"""Builds kaggle/pramaan_smoke.ipynb: loads Patram 1.5 on Kaggle 2x T4 and reads one synthetic Form 16 page."""
import json, pathlib
root = pathlib.Path(__file__).resolve().parents[1]
cells = []
def code(src): cells.append({"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": src})
code("!pip -q install 'transformers==4.57.6' accelerate einops huggingface_hub 2>&1 | tail -2\n!nvidia-smi --query-gpu=name,memory.total --format=csv")
for f in ["pramaan/__init__.py", "pramaan/tax.py", "pramaan/synth.py", "pramaan/schema.py", "pramaan/backends.py", "pramaan/reader.py"]:
    p = root / f
    src = p.read_text() if p.exists() else ""
    code(f"import os; os.makedirs('pramaan', exist_ok=True)\nopen('{f}','w').write({src!r})")
code("""import os, time, json, random
from kaggle_secrets import UserSecretsClient
os.environ['HF_TOKEN'] = UserSecretsClient().get_secret('HF_TOKEN')
from huggingface_hub import snapshot_download
t=time.time()
path = snapshot_download('bharatgenai/Patram1.5-7B', token=os.environ['HF_TOKEN'])
print('download s', round(time.time()-t), path)
print(open(os.path.join(path,'examples','hf_examples.py')).read()[:6000])""")
code("""import torch
from pramaan.backends import PatramHF
t=time.time()
b = PatramHF(path, token=os.environ['HF_TOKEN'], dtype='float16')
print('load s', round(time.time()-t)); print(b.model.hf_device_map if hasattr(b.model,'hf_device_map') else '')
for i in range(torch.cuda.device_count()): print(i, torch.cuda.memory_allocated(i)/1e9)""")
code("""from pramaan.synth import make_case, write_case
from pramaan.reader import schema_prompt, qa_prompt, injection_prompt, parse_json
from pathlib import Path
from PIL import Image
c = make_case(random.Random(3), 'smoke'); meta = write_case(c, Path('smoke'))
img = Image.open('smoke/form16_part_a.png').convert('RGB')
from pramaan.schema import PAGES
for prompt in [schema_prompt('form16_part_a', list(PAGES['form16_part_a'])), qa_prompt('form16_part_a','total_tds'), injection_prompt()]:
    t=time.time(); a = b.ask(img, prompt); print(round(time.time()-t,1),'s | p_min', a.min_prob); print(a.text[:1500]); print('---')
print('TRUTH', json.dumps(meta['fields']['form16_part_a']))""")
nb = {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"}}, "nbformat": 4, "nbformat_minor": 5}
out = root / "kaggle"; out.mkdir(exist_ok=True)
(out / "pramaan_smoke.ipynb").write_text(json.dumps(nb, indent=1))
print("ok")
