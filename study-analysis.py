"""Reproduce an exported IHC study's descriptive comparison without API calls."""
import argparse
import json
from pathlib import Path
from pathadinai.study_stats import evaluate
from pathadinai.study_api import csv_bytes

if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study_json',type=Path)
    parser.add_argument('--output',type=Path,default=Path('study-analysis-output'))
    args=parser.parse_args()
    stats=evaluate(json.loads(args.study_json.read_text(encoding='utf-8')))
    args.output.mkdir(parents=True,exist_ok=True)
    (args.output/'comparison.json').write_text(json.dumps(stats,ensure_ascii=False,indent=2),encoding='utf-8')
    (args.output/'results.csv').write_bytes(csv_bytes(stats['rows']))
    print('Saved comparison.json and results.csv in',args.output.resolve())
