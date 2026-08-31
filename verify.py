import os, sys
sys.path.insert(0, 'config')
results = []

# Packages
try:
    import langdetect, sklearn, networkx, pandas, matplotlib
    results.append(('PACKAGES', 'OK'))
except Exception as e:
    results.append(('PACKAGES', f'FAIL: {e}'))

# Agent files
for agent in ['language_agent', 'bias_agent', 'credibility_agent']:
    results.append((agent, 'OK' if os.path.exists(f'agents/{agent}.py') else 'MISSING'))

# Folders
for folder in ['data/datasets', 'research/experiments', 'models']:
    results.append((folder, 'OK' if os.path.exists(folder) else 'MISSING'))

# RSS sources
try:
    import settings
    count = len(settings.RSS_SOURCES)
    results.append(('RSS sources', 'OK' if count >= 20 else f'LOW ({count} sources)'))
except Exception as e:
    results.append(('RSS sources', f'FAIL: {e}'))

# Orchestrator
try:
    with open('orchestrator.py', encoding='utf-8') as f:
        orch = f.read()
    for step in ['language_agent', 'credibility_agent', 'bias_agent']:
        results.append((f'orchestrator-{step}', 'OK' if step in orch else 'MISSING'))
except Exception as e:
    results.append(('orchestrator', f'FAIL: {e}'))

# DB columns
try:
    with open('db.py', encoding='utf-8') as f:
        db = f.read()
    for col in ['credibility_score', 'bias_score', 'language']:
        results.append((f'db-{col}', 'OK' if col in db else 'MISSING'))
except Exception as e:
    results.append(('db.py', f'FAIL: {e}'))

# Baseline file
results.append(('baseline_comparison', 'OK' if os.path.exists('research/experiments/baseline_comparison.py') else 'MISSING'))

# Print report
print()
print('=' * 50)
print('VERIFICATION REPORT')
print('=' * 50)
all_ok = True
for name, status in results:
    icon = 'OK' if status == 'OK' else 'FAIL'
    print(f'  [{icon}] {name:<35} {status}')
    if status != 'OK':
        all_ok = False
print('=' * 50)
print('ALL DONE' if all_ok else 'FIX THE FAILING ITEMS')