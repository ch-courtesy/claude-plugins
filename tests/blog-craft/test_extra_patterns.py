import json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / 'plugins/blog-craft/skills/post-rubric/scripts'
sys.path.insert(0, str(SCRIPTS))
import auto_items

POST = '# 고양이 사료 고르기\n\n## 사료 성분 비교\n\n사료 봉투의 성분표를 먼저 봅니다.\n\n```text\n사료 코드 블록\n```\n'
PATTERNS = {'version': 1, 'patterns': [
    {'id': 'XP001', 'regex': '사료', 'scope': ['blog'], 'where': 'body', 'good': '먹이'},
    {'id': 'XP002', 'regex': '고양이', 'scope': ['blog', 'prose'], 'where': 'title', 'good': '반려묘'},
    {'id': 'XP003', 'regex': '성분', 'scope': ['blog'], 'where': 'heading', 'good': '원료'},
    {'id': 'XP004', 'regex': '봉투', 'scope': ['prose'], 'where': 'body', 'good': '포장'},
]}


class ExtraPatternTests(unittest.TestCase):
    def setUp(self):
        (ROOT / '.tmp').mkdir(exist_ok=True)
        self.dir = Path(tempfile.mkdtemp(dir=ROOT / '.tmp'))
        self.patterns = self.write('patterns.json', json.dumps(PATTERNS, ensure_ascii=False))
        self.post = self.write('post.md', POST)

    def tearDown(self):
        shutil.rmtree(self.dir)

    def write(self, name, text):
        path = self.dir / name
        path.write_text(text, encoding='utf-8')
        return str(path)

    def run_script(self, name, *args, env_value=None):
        env = {k: v for k, v in os.environ.items() if k != 'CRAFT_EXTRA_PATTERNS'}
        if env_value is not None:
            env['CRAFT_EXTRA_PATTERNS'] = env_value
        return subprocess.run([sys.executable, '-X', 'utf8', str(SCRIPTS / name), *args],
                              capture_output=True, encoding='utf-8', env=env)

    def hits(self, *paths):
        return [(h['id'], h['line'], h['where']) for h in auto_items.external_hits(POST, auto_items.load_extra_patterns(list(paths), 'blog'))]

    def test_where_and_scope(self):
        # 본문 줄의 '사료'만 걸리고 코드 블록·소제목·제목의 '사료'는 body 패턴에 걸리지 않는다. prose 전용 XP004 는 빠진다.
        self.assertEqual(self.hits(self.patterns), [('XP002', 1, 'title'), ('XP003', 3, 'heading'), ('XP001', 5, 'body')])

    def test_no_hit(self):
        path = self.write('none.json', json.dumps({'version': 1, 'patterns': [
            {'id': 'XP009', 'regex': '강아지', 'scope': ['blog'], 'where': 'body', 'good': '개'}]}))
        self.assertEqual(self.hits(path), [])

    def test_missing_and_broken_files_are_skipped_with_warning(self):
        broken = self.write('broken.json', '{"version": 1, "patterns": [')
        result = self.run_script('auto_items.py', self.post, '--extra-patterns', str(self.dir / 'missing.json'), '--extra-patterns', broken)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stderr.count('경고: 외부 패턴 파일을 건너뜀'), 2)
        self.assertEqual(result.stdout, self.run_script('auto_items.py', self.post).stdout)

    def test_env_list_and_flag_priority(self):
        out = self.run_script('auto_items.py', self.post, env_value=f'{self.dir / "missing.json"};{self.patterns}')
        self.assertEqual(len(json.loads(out.stdout)['external']), 3)
        self.assertIn('missing.json', out.stderr)
        # 플래그가 있으면 환경변수는 읽지 않는다.
        flag = self.run_script('auto_items.py', self.post, '--extra-patterns', self.patterns, env_value=str(self.dir / 'missing.json'))
        self.assertEqual(flag.stderr, '')

    def test_without_patterns_output_is_unchanged(self):
        out = self.run_script('auto_items.py', self.post).stdout
        self.assertEqual(out, json.dumps(auto_items.check(POST), ensure_ascii=False, indent=2) + '\n')

    def test_score_adds_one_finding_per_hit_without_changing_score(self):
        rubric = ROOT / 'plugins/blog-craft/skills/post-rubric/references/rubric.json'
        data = json.loads(rubric.read_text(encoding='utf-8'))
        review = self.write('review.json', json.dumps({'type': data['types'][0], 'items': [
            {'id': i['id'], 'score': 0, 'evidence': ''} for i in data['items'] if not i.get('auto')]}))
        args = ['--rubric', str(rubric), '--post', self.post, '--review', review, '--reviewer', 'codex']
        plain = json.loads(self.run_script('score.py', *args).stdout)
        extra = json.loads(self.run_script('score.py', *args, '--extra-patterns', self.patterns).stdout)
        self.assertEqual(plain['score'], extra['score'])
        added = extra['findings'][len(plain['findings']):]
        self.assertEqual([(f['location'], f['suggestion']) for f in added], [('1행', '반려묘'), ('3행', '원료'), ('5행', '먹이')])
        self.assertTrue(all(f['issue'].startswith('[외부 XP00') for f in added))


if __name__ == '__main__':
    unittest.main()
