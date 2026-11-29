import gzip
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import analyze_v12_matrix as analysis
import finalize_v12_matrix as finish

class PostprocessingTests(unittest.TestCase):
    def test_all_contrasts_and_empty_receipt_cohorts(self):
        blocks=[]
        value={'A':0,'B':1,'C':2,'D':3,'E':6}
        for seed in analysis.SEEDS:
            for v in 'ABCDE':
                arms={}
                for arm in ['N','I']:
                    checkpoint={m:(value[v] if arm=='I' else 0) for m in analysis.METRICS}
                    checkpoint['receipt_cohort']={'rows':[],'any_use_fraction':None}
                    arms[arm]={'checkpoints':{'24':checkpoint,'48':checkpoint}}
                blocks.append({'seed':seed,'variant':v,'arms':arms})
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'research').mkdir()
            (root/'research/live_autonomy_v12_2026-10-14.json').write_text(json.dumps({'blocks':blocks,'calls':0,'estimated_usd_returned_usage':0}))
            with patch.object(analysis,'ROOT',root):analysis.main()
            out=json.loads((root/'research/v12_contrasts_2026-10-14.json').read_text())
            r=next(r for r in out['contrasts'] if r['contrast']=='FR_interaction' and r['arm']=='I_minus_N')
            self.assertEqual(r['mean'],2);self.assertEqual(r['bootstrap_95_percentile'],[2,2])
            self.assertEqual(len(out['receipt_cohorts']),80)
            self.assertTrue(all(r['mean']==0 for r in out['same_trajectory_48_minus24']))
    def test_separate_E_authorization_registry_is_merged_without_lost_updates(self):
        base={'status':'completed','completed':[{'variant':'B','seed':4101,'directory':'b'}],
              'failures':[],'targets':['B-seed4101'],'pid':123}
        extra={'status':'running','completed':[],'failures':[],'targets':['E-seed4101'],'pid':456}
        merged=finish.merge_recovery_registries([base,extra])
        self.assertEqual(merged['active_pids'],[456]);self.assertEqual(merged['status'],'running')
        extra.update(status='completed',completed=[{'variant':'E','seed':4101,'directory':'e'}])
        merged=finish.merge_recovery_registries([base,extra])
        self.assertEqual({r['directory'] for r in merged['completed']},{'b','e'})
        self.assertEqual(merged['active_pids'],[])

    def test_recovered_cells_replace_failures_without_double_counting(self):
        completed=[{'variant':v,'seed':s} for v in 'ABCDE' for s in range(4101,4109)]
        failed=completed[:3]
        dispatch={'status':'incomplete','completed':completed[3:],'failures':failed}
        recovery={'status':'running','completed':failed,'failures':[]}
        view=finish.completion_view(dispatch,recovery)
        self.assertEqual(view['completed_pairs'],40);self.assertFalse(view['all_complete'])
        recovery['status']='completed'
        self.assertTrue(finish.completion_view(dispatch,recovery)['all_complete'])
        recovery['completed']=failed[:-1]
        self.assertEqual(len(finish.completion_view(dispatch,recovery)['outstanding_failures']),1)

    def test_recovery_archives_include_original_and_resumed_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);old=root/'old';new=root/'new';rep=root/'new-replay'
            for p in [old,new,rep]:p.mkdir()
            (old/'manifest.json').write_text('{}')
            (new/'manifest.json').write_text(json.dumps({'resume':{'source':str(old)}}))
            self.assertEqual(finish.recovery_archive_folders(new),[new,rep,old])

    def test_archive_losslessness_and_secret_scan(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);folder=root/'runs/fixture';folder.mkdir(parents=True);(root/'research/trace_archives').mkdir(parents=True)
            (folder/'record.json').write_text('{"a":1}')
            with gzip.open(folder/'transport-records.jsonl.gz','wt') as out:out.write('fixture content')
            with patch.object(finish,'ROOT',root):
                records=finish.archive_pair([folder],'fixture',b'nonexistent-secret')
                self.assertTrue(records[0]['verified'])
                self.assertEqual(records,finish.archive_pair([folder],'fixture',b'nonexistent-secret'))
                with self.assertRaises(AssertionError):finish.archive_pair([folder],'secret',b'fixture content')
if __name__=='__main__':unittest.main()
