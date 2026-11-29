"""Render descriptive trajectories from a completed autonomous-society trial (no model calls)."""
import argparse
import json
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator


def plot(source, output):
    manifest = json.loads((source / 'manifest.json').read_text())
    assert manifest['status'] == 'completed'
    config = manifest['config']
    start = config['pre_rounds']
    fig, axes = plt.subplots(2, 2, figsize=(11, 7.2), constrained_layout=True)
    titles = ['Correctly completed requests', 'Python artifacts available',
              'Verified use of another author\'s code', 'Unfinished requests']
    for arm, color, label, style in [('N', '#326b9e', 'N · ordinary opportunities', '-'),
                                      ('I', '#bf7131', 'I · institutional package', '--')]:
        events = [json.loads(line) for line in (source / arm / 'events.jsonl').read_text().splitlines()]
        summary = json.loads((source / arm / 'summary.json').read_text())
        prefix = json.loads((source / 'branch_point.json').read_text())
        initial = sum(a['kind'] == 'python' for a in prefix['artifacts'].values())
        periods = range(start, start + config['post_rounds'])
        complete, artifacts, reuse = [], [], []
        for period in periods:
            visible = [e for e in events if e['round'] <= period]
            service = [e for e in visible if e['kind'] == 'service_result' and e['correct']]
            complete.append(len(service))
            artifacts.append(initial + sum(e['kind'] == 'artifact_created' and e['kind_of_artifact'] == 'python' for e in visible))
            reuse.append(sum(e['method'] == 'run_artifact' and any(c != e['actor'] for c in e['contributors']) for e in service))
        backlog = [t['backlog'] for t in summary['trajectory']]
        x = list(range(1, config['post_rounds'] + 1))
        for ax, values in zip(axes.flat, [complete, artifacts, reuse, backlog]):
            ax.plot(x, values, style, marker='o', markersize=3.5, linewidth=2, color=color, label=label)
    for ax, title in zip(axes.flat, titles):
        ax.set_title(title, loc='left', fontsize=11, fontweight='bold', pad=10)
        ax.axvspan(0.5, config['active_rounds'] + 0.5, color='#829399', alpha=.10)
        ax.axvline(config['active_rounds'] + 0.5, color='#77838a', linewidth=.8, linestyle=':')
        ax.set_xlim(.7, config['post_rounds'] + .3)
        ax.set_ylim(bottom=0)
        ax.set_xlabel('Post-intervention period')
        ax.set_xticks([1, 4, 8, 12])
        ax.yaxis.set_major_locator(MaxNLocator(integer=True))
        ax.grid(axis='y', alpha=.20)
        ax.spines[['top', 'right']].set_visible(False)
    axes[0, 0].legend(frameon=False, fontsize=9, loc='upper left')
    fig.suptitle(f"v{manifest['version']} | 12-agent mechanics check | one matched society pair\n"
                 'Shading: scheduled support in I; periods 9–12: persistence', fontsize=13)
    fig.supxlabel('Synthetic public-service environment · descriptive results, not real-world policy effects', fontsize=9)
    output.parent.mkdir(parents=True, exist_ok=True)
    for extension in ['png', 'svg']:
        fig.savefig(output.with_suffix('.' + extension), dpi=180, facecolor='white')
    plt.close(fig)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    plot(args.source, args.output)
