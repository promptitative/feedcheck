import json
import re
import subprocess
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import build


class SourceTests(unittest.TestCase):
    def test_token_scoped_to_api(self):
        with patch.dict(build.os.environ, {'FEEDCHECK_ACTIONS_TOKEN': 'test-only'}), \
                patch.object(build.http.client, 'HTTPSConnection') as https:
            conn = https.return_value
            conn.getresponse.return_value.status = 200
            conn.getresponse.return_value.read.return_value = b'[]'
            build.get('api.github.com', '/')
            self.assertIn('Authorization', conn.request.call_args.kwargs['headers'])
            build.get('raw.githubusercontent.com', '/')
            self.assertNotIn('Authorization', conn.request.call_args.kwargs['headers'])

    def test_line_numbers_and_literals(self):
        code = """// param!(FavoriteWeight, f64, "a", 8.0);
        /* param!(FavoriteWeight, f64, "b", 4.0);
        */
        param!(FavoriteWeight, f64, "weight", -2.52e1);
        param!(ContentDedupEnabled, bool, "flag", false,);
        """
        self.assertEqual(build.parse(code, build.RANKER),
                         {'FavoriteWeight': [-25.2, 4], 'ContentDedupEnabled': [False, 5]})

    def test_unknown_or_ambiguous_definition(self):
        line = 'param!(ContentDedupEnabled, bool, "flag", true);'
        for source in ('', line*2, line+'param!(FavoriteWeight, f64, "x", other());'):
            with self.assertRaises(ValueError):
                build.parse(source, build.RANKER)

    def test_off_vs_missing(self):
        key = 'ContentDedupEnabled'
        off = {key: [False, 4]}
        self.assertEqual(build.changes({}, off)[0]['kind'], 'added')
        self.assertEqual(build.changes(off, {})[0]['kind'], 'removed')
        self.assertEqual(build.changes(off, {key: [True, 6]})[0]['kind'], 'changed')
        self.assertEqual(build.changes(off, {key: [False, 6]}), [])

    def test_parent_and_cutoff(self):
        now = datetime(2026, 12, 13, tzinfo=timezone.utc)
        chain = [{'sha': str(i)*40, 'parents': [{'sha': str(i+1)*40}],
                  'commit': {'committer': {'date': (now-timedelta(days=d)).isoformat()}}}
                 for i, d in enumerate((0, 30, 31))]
        with patch.object(build, 'get', return_value=json.dumps(chain)):
            self.assertEqual([c['sha'] for c in build.history(now)], ['2'*40,'1'*40,'0'*40])
        for bad in (chain[:1], chain[::2]):
            with patch.object(build, 'get', return_value=json.dumps(bad)), self.assertRaises(ValueError):
                build.history(now)

    def test_artifact(self):
        files = list(build.OUT.iterdir())
        self.assertEqual({p.name for p in files}, {'index.html','example.html','card.png','mark.svg'})
        self.assertTrue(all(p.is_file() and not p.is_symlink() for p in files))
        page = (build.OUT / 'index.html').read_text()
        self.assertNotIn('/* SNAPSHOT */null', page)
        self.assertNotIn('<script', (build.OUT / 'example.html').read_text())
        self.assertNotIn('</script><img', build.render({'name': '</script><img'}))
        script, = re.findall(r'<script>(.*?)</script>', page, flags=re.S)
        subprocess.run(['node', '--check'], input=script, text=True, check=True)
        assertions = """
        const assert = require('node:assert/strict');
        assert.equal(Object.keys(db.current).length,29);
        const cap=field('ColdStartFollowerCap'), age=field('ColdStartMaxPostAgeSecs')/60;
        const limit=field('ColdStartImpressionThreshold');
        if(limit>0 && Number.isInteger(age)){
          assert.match(coldResult(cap,age,limit-1,'post')[0], /^Passes/);
          assert.match(coldResult(cap+1,age,limit-1,'post')[0], /^Outside/);
          assert.match(coldResult(cap,age,limit-1,'reply')[0], /^Outside/);
        }
        assert.match(coldResult(cap,age,limit,'post')[0], /^Outside/);
        for(const key of Object.keys(facts)) assert(checkedFact(key).url.startsWith(root+'blob/'+db.head+'/'));
        for(const k of Object.keys(db.reviews)){
          db.reviews[k].ok=false;
          assert(!checkedFact(k).ok);
        }
        """
        subprocess.run(['node','-'],input=script.rsplit('init();',1)[0]+assertions,text=True,check=True)
