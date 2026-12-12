"""Offline web-component fixture: no browser, network, cookies or stored login data."""
import ast
import json
from pathlib import Path
import shutil
import subprocess
import unittest


def expressions():
    tree = ast.parse(Path(__file__).with_name('server.py').read_text())
    nodes = [node for node in tree.body if
             isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in ('CREDENTIAL', 'DOM_ROOTS', 'PAGE_CHECK', 'PAGE_STATE') for t in node.targets)
             or isinstance(node, ast.FunctionDef) and node.name in ('guarded_dom', 'links_expression', 'text_expression')]
    namespace = {'json': json}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), 'server.py', 'exec'), namespace)
    return namespace


class ShadowTextTests(unittest.TestCase):
    def run_fixture(self, expression, login=False, origin='https://www.dba.dk'):
        node = shutil.which('node')
        if not node:
            self.fail('Node is required for the offline DOM fixture')
        fixture = r'''
const vm = require('node:vm');
const hiddenSecret = {shadowRoot:null,getClientRects:()=>[],querySelectorAll:()=>[]};
const password = {type:'password',getClientRects:()=>[{}]};
const shadow = {
  textContent:'WRONG: do not read raw hidden contents SECRET',
  querySelectorAll(selector) {
    if (selector === '*') return [];
    if (selector.startsWith('input')) return LOGIN ? [password] : [];
    return [avatar, messages];
  },
  children:[]
};
const item = (text, href='https://www.dba.dk/messages') => ({tagName:'A', innerText:text, href, children:[], shadowRoot:null,
  getClientRects:()=>[{}],getAttribute:()=>null,matches:()=>false,hasAttribute:()=>false});
const avatar=item('Min DBA'), messages=item('Beskeder');
shadow.children=[avatar,messages];
const host={shadowRoot:shadow,getClientRects:()=>[{}],matches:()=>false};
const body={innerText:'Popular listings',matches:()=>false,getAttribute:()=>null,
  querySelectorAll:()=>[host,hiddenSecret]};
const document={body,title:'DBA',readyState:'complete',querySelector:()=>body,
  querySelectorAll:s=>s==='*'?[host,hiddenSecret]:[]};
const originalQuery=document.querySelectorAll;
document.querySelectorAll=s=>s==='a[href]'?[item('External','https://other.example/'),
  item('Sign in','https://www.dba.dk/login'),item('Private token','https://www.dba.dk/message?token=fake')]:originalQuery(s);
try {
  const result = vm.runInNewContext(EXPR,{document,location:{origin:ORIGIN,pathname:'/'},URL,getComputedStyle:()=>({visibility:'visible'})});
  process.stdout.write(JSON.stringify(result));
} catch (error) { process.stdout.write(JSON.stringify({error:error.message})); }
'''.replace('LOGIN', json.dumps(login)).replace('ORIGIN', json.dumps(origin)).replace('EXPR', json.dumps(expression))
        result = subprocess.run([node, '-e', fixture], text=True, capture_output=True, check=True)
        return json.loads(result.stdout)

    def test_visible_shadow_header_precedes_large_page_body(self):
        text = self.run_fixture(expressions()['text_expression'](None, 'https://www.dba.dk'))
        self.assertIn('Min DBA', text)
        self.assertIn('Beskeder', text)
        self.assertIn('Popular listings', text)
        self.assertNotIn('SECRET', text)
        self.assertLess(text.index('Min DBA'), text.index('Popular listings'))

    def test_shadow_password_still_blocks_page(self):
        state = self.run_fixture(expressions()['PAGE_STATE'], login=True)
        self.assertTrue(state['blocked'])

    def test_text_read_refuses_redirect_and_login_in_extraction(self):
        expression = expressions()['text_expression'](None, 'https://www.dba.dk')
        for kwargs, error in (({'origin': 'https://other.example'}, 'Unexpected origin'),
                              ({'login': True}, 'Login required')):
            with self.subTest(**kwargs):
                self.assertEqual(self.run_fixture(expression, **kwargs), {'error': error})

    def test_links_expose_only_local_labels_and_resolve_exact_match(self):
        links = expressions()['links_expression']
        origin = 'https://www.dba.dk'
        self.assertEqual(self.run_fixture(links(origin, None)), ['Min DBA', 'Beskeder'])
        self.assertEqual(self.run_fixture(links(origin, 'Beskeder')), [origin + '/messages'])
        self.assertEqual(self.run_fixture(links(origin, 'External')), [])
        self.assertIn('error', self.run_fixture(links(origin, None), login=True))


if __name__ == '__main__':
    unittest.main()
