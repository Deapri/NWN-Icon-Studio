"""Run with python -m unittest. All the geometry and images here are synthetic."""
import base64
from pathlib import Path
import io
import json
import shutil
import limits as L
import subprocess
import struct
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

from icon_studio import Workspace, DesktopSession, Busy, QueryBudget, locations_file
from resources import Library,plt_pixels,rgba_pixels,table
from studio import Scene,run,validate
from painter import camera,camera_matrix,colorize,encode_plt,pair
from models import parse, ModelReadError, ModelLimit

MODEL=b"""newmodel charm
node dummy root
 parent null
 position 1 0 0
endnode
node trimesh gem
 parent root
 bitmap cloth
 verts 3
 -1 0 0
 0 0 2
 1 0 0
 tverts 3
 0 0 0
 0.5 1 0
 1 0 0
 faces 1
 0 1 2 1 0 1 2 0
endnode
node dummy torso_g
 parent root
 position -1 0 0
endnode
"""
TABLE=b'2DA V2.0\n\nHIDECHEST HIDEBELT\n12 1 0\n39 0 0\n'


class TestDesktopSession(unittest.TestCase):
    def setUp(self):
        self.now=0
        self.session=DesktopSession(lambda:self.now)

    def test_editor_limit_and_reuse(self):
        for _ in range(L.EDITORS):
            self.assertTrue(self.session.enter(True))
        self.assertFalse(self.session.enter(True))
        self.session.leave(True)
        self.assertTrue(self.session.enter(True))

    def test_query_budget_recovers(self):
        budget=QueryBudget(lambda:self.now)
        for _ in range(L.QUERY_BURST):
            budget.take()
        with self.assertRaises(Busy):
            budget.take()
        self.now+=1
        for _ in range(L.QUERIES_PER_SECOND):
            budget.take()
        with self.assertRaises(Busy):
            budget.take()

    def test_no_browser_opens(self):
        self.now=119
        self.assertFalse(self.session.expired())
        self.now=120
        self.assertTrue(self.session.expired())
        self.assertFalse(self.session.enter(editor=True))

    def test_refresh_and_multiple_tabs(self):
        s=self.session
        self.assertTrue(s.enter(editor=True))
        self.now=3600
        self.assertFalse(s.expired())
        s.leave(editor=True)
        self.now+=19
        self.assertFalse(s.expired())
        self.assertTrue(s.enter(editor=True))
        self.assertTrue(s.enter(editor=True))
        s.leave(editor=True)
        self.now+=300
        self.assertFalse(s.expired())
        s.leave(editor=True)
        self.now+=20
        self.assertTrue(s.expired())

    def test_disconnected_export(self):
        s=self.session
        s.enter(editor=True)
        s.enter(editor=False)
        s.leave(editor=True)
        self.now=99
        self.assertFalse(s.expired())
        s.leave(editor=False)
        self.assertTrue(s.expired())
        self.assertFalse(s.enter(editor=False))


class TestStudio(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.src=self.root/'input'
        self.src.mkdir()
        for name in ('pfh0_robe012','pfh0_robe039','pfh0_chest077','wswls_m_001'):
            (self.src/(name+'.mdl')).write_bytes(MODEL)
        self.a=np.array([[[100,3],[90,4]],[[180,2],[210,6]]],np.uint8)
        (self.src/'cloth.plt').write_bytes(encode_plt(self.a))
        (self.src/'parts_robe.2da').write_bytes(TABLE)
        self.lib=Library([str(self.src)])

    def test_cache_lru_size_and_reload(self):
        for label in ('a','b','c'):
            (self.src/(label+'.2da')).write_bytes(TABLE)
        lib=Library([str(self.src)])
        a,b,c=[lib.default(label+'.2da') for label in ('a','b','c')]
        with patch.object(L,'CACHE_TABLES',2):
            first=lib.rows(a)
            lib.rows(b)
            self.assertIs(first,lib.rows(a))
            lib.rows(c)
            self.assertEqual(list(lib.cache),[a,c])
            self.assertEqual(lib.rows(b),first)
            self.assertEqual(list(lib.cache),[c,b])
        with patch.object(L,'CACHE_BYTES',1):
            lib=Library([str(self.src)])
            self.assertEqual(lib.rows(a),first)
            self.assertFalse(lib.cache)
            self.assertEqual(lib.cache_bytes,0)
            with patch('resources.table',wraps=table) as load:
                lib.row_options(a,column='hidechest')
                load.assert_called_once()

    def test_cache_evicts_by_bytes(self):
        from resources import table_bytes
        (self.src/'second.2da').write_bytes(TABLE)
        with patch.object(L,'CACHE_BYTES',table_bytes(table(TABLE))):
            lib=Library([str(self.src)])
            for ref in lib.tables:
                lib.rows(ref.origin)
                self.assertLessEqual(lib.cache_bytes,L.CACHE_BYTES)
            self.assertEqual(len(lib.cache),1)

    def test_scan_is_atomic_and_destination_is_pinned(self):
        ui=Workspace({})
        a=ui.api('scan',dict(paths=[str(self.src)],output=str(self.root)))
        old=ui.lib
        with patch.object(L,'RESOURCES',1), self.assertRaises(ValueError):
            ui.api('scan',dict(paths=[str(self.src)],output=str(self.src)))
        self.assertIs(ui.lib,old)
        self.assertEqual(ui.output,self.root.resolve())
        job=dict(models=['pfh0_robe012'],settings={})
        with self.assertRaisesRegex(ValueError,'output folder'):
            ui.api('export',dict(version=a['version'],jobs=[job],output=str(self.src)))
        self.assertFalse(list(self.src.glob('icon-run-*')))
        ui.api('scan',dict(paths=[str(self.src)]))
        self.assertIsNot(ui.lib,old)
        self.assertIsNone(ui.output)

    def test_applied_locations_survive_refresh_and_restart(self):
        file=self.root/'config'/'locations.json'
        extra=self.root/'Second source – été'
        extra.mkdir()
        paths=[str(extra.resolve()),str(self.src.resolve())]
        output=str(self.root.resolve())
        ui=Workspace({},file)
        self.assertTrue(ui.api('init',{})['remember'])
        self.assertFalse(file.exists())
        scan=ui.api('scan',dict(paths=paths,output=output,remember=True))
        self.assertEqual(json.loads(file.read_text(encoding='utf8')),dict(paths=paths,output=output))
        original=ui.lib
        refresh=ui.api('init',{})
        self.assertEqual(refresh['active'],scan)
        self.assertIs(ui.lib,original)
        self.assertEqual(refresh['paths'],paths)
        self.assertEqual(refresh['output'],output)
        job=dict(models=['pfh0_robe012'],settings={})
        recipe=ui.api('recipe',dict(version=scan['version'],jobs=[job]))
        result=ui.api('export',dict(version=scan['version'],output=output,**recipe))
        report=json.loads((Path(result['path'])/'report.json').read_text())
        for data in (recipe,report):
            self.assertNotIn(output,json.dumps(data,ensure_ascii=False).replace('\\\\','\\'))
            self.assertNotIn('remember',data)
        # An automatic scan must preserve the stored paths even when a source disappears.
        saved=file.read_bytes()
        fresh=Workspace({},file)
        info=fresh.api('init',{})
        loaded=fresh.api('scan',dict(paths=info['paths'],output=info['output']))
        self.assertEqual(loaded['paths'],paths)
        self.assertEqual(loaded['output'],output)
        self.assertEqual(file.read_bytes(),saved)
        extra.rmdir()
        reopened=Workspace({},file)
        init=reopened.api('init',{})
        self.assertEqual(init['paths'],paths)
        self.assertEqual(init['output'],output)
        self.assertIsNone(reopened.lib)
        self.assertIsNone(reopened.output)
        with self.assertRaises(ValueError):
            reopened.api('scan',dict(paths=paths,output=output))
        self.assertEqual(Workspace({},file).api('init',{})['paths'],paths)

    def test_locations_opt_out_and_explicit_overrides(self):
        file=self.root/'locations.json'
        paths=[str(self.src.resolve())]
        ui=Workspace({},file)
        ui.api('scan',dict(paths=paths,output=str(self.root),remember=True))
        before=file.read_bytes()
        for args in (dict(paths=['from-cli']),dict(output='from-cli'),dict(jobs=[{}])):
            init=Workspace(args,file).api('init',{})
            self.assertEqual(init.get('paths'),args.get('paths'))
            for k,v in args.items():
                self.assertEqual(init[k],v)
        ui.api('scan',dict(paths=paths))  # automatic scan or Rescan
        self.assertEqual(file.read_bytes(),before)
        with self.assertRaises(ValueError):
            ui.api('scan',dict(paths=paths,output=str(self.root/'missing'),remember=False))
        self.assertEqual(file.read_bytes(),before)
        ui.api('scan',dict(paths=paths,remember=False))
        self.assertEqual(json.loads(file.read_bytes()),{'remember':False})
        self.assertEqual(ui.api('init',{})['active']['paths'],paths)
        restarted=Workspace({},file).api('init',{})
        self.assertFalse(restarted['remember'])
        self.assertFalse(restarted.get('paths'))
        ui.api('scan',dict(paths=paths,remember=True))
        self.assertEqual(Workspace({},file).api('init',{})['output'],'')

    def test_bad_or_unwritable_locations_do_not_block_the_library(self):
        file=self.root/'locations.json'
        args=dict(paths=[str(self.src.resolve())],output='',remember=True)
        for raw in (b'broken',b'[]',b'{"paths":["relative"]}',b'{"paths":[1]}',b'{"paths":[]}'):
            file.write_bytes(raw)
            init=Workspace({},file).api('init',{})
            self.assertIn('locationWarning',init)
            self.assertFalse(init.get('paths'))
        file.write_text(json.dumps(args))
        with patch.object(L,'LOCATION_BYTES',8):
            self.assertIn('locationWarning',Workspace({},file).api('init',{}))
        ui=Workspace({},file)
        old=file.read_bytes()
        contents=set(self.root.iterdir())
        with patch.object(Path,'replace',side_effect=PermissionError('unwritable')):
            info=ui.api('scan',dict(args,remember=False))
        self.assertIn('locationWarning',info)
        self.assertEqual(file.read_bytes(),old)
        self.assertEqual(set(self.root.iterdir()),contents)
        self.assertEqual(ui.api('init',{})['active']['version'],info['version'])
        self.assertIsNotNone(ui.lib)

    def test_locations_file_per_user(self):
        with patch.dict('os.environ',{'LOCALAPPDATA':str(self.root),'XDG_CONFIG_HOME':str(self.root)}):
            with patch('sys.platform','win32'):
                self.assertEqual(locations_file(),self.root/'NWN Icon Studio'/'locations.json')
            with patch('sys.platform','linux'):
                self.assertEqual(locations_file(),self.root/'nwn-icon-studio'/'locations.json')
            with patch('sys.platform','darwin'),patch.object(Path,'home',return_value=self.root):
                self.assertEqual(locations_file(),self.root/'Library'/'Application Support'/'NWN Icon Studio'/'locations.json')

    def test_read_limits_and_totals(self):
        ui=Workspace({})
        self.assertEqual(ui.api('init',{})['limits'],L.editor_limits())
        version=ui.api('scan',dict(paths=[str(self.src)]))['version']
        d=dict(table='',row='',column='',pattern='',prefix='',filter='',version=version)
        with patch.object(L,'MATCHES',1):
            r=ui.api('find',d)
            self.assertEqual(len(r['matches']),1)
            self.assertEqual(r['total'],len(ui.lib.names))
        with self.assertRaises(ValueError):
            ui.api('find',dict(d,filter='a'*(L.QUERY_CHARS+1)))
        with patch.object(L,'TABLE_ROWS',1), self.assertRaises(ValueError):
            table(TABLE)
        with patch.object(L,'TABLE_CELLS',1), self.assertRaises(ValueError):
            table(TABLE)
        with patch.object(L,'JOBS',1), self.assertRaises(ValueError):
            run(self.lib,[{},{}],str(self.root))
        self.assertFalse(list(self.root.glob('icon-run-*')))

    def test_busy_and_stop(self):
        ui=Workspace({})
        ui.progress=[1,2]
        with ui.mutex, patch.object(L,'WORK_WAIT_SECONDS',0):
            with self.assertRaises(Busy):
                ui.api('init',{})
            self.assertEqual(ui.api('progress',{}),[1,2])
            self.assertTrue(ui.api('stop',{}))
            self.assertFalse(ui.advance(2,2))

    def test_browse_icon_sources(self):
        ui=Workspace({})
        for name in ('sample.HAK','nwn_base.key','a.plt','ignore.txt'):
            (self.src/name).touch()
        (self.src/'nested').mkdir()
        def listing(kind):
            return ui.api('browse',dict(kind=kind,path=str(self.src)))['entries']
        files={name for name,_,_ in listing('files')}
        self.assertTrue({'sample.HAK','nwn_base.key','a.plt','nested'}<=files)
        self.assertNotIn('ignore.txt',files)
        for kind in ('source','output'):
            self.assertEqual([name for name,_,_ in listing(kind)],['nested'])
        with self.assertRaises(ValueError):
            listing('other')
        with self.assertRaises(ValueError):
            ui.api('browse',dict(kind='files',path='relative'))

    def test_single_picker_timeout_and_cleanup(self):
        ui=Workspace({})
        with patch('subprocess.Popen') as spawn:
            with self.assertRaises(ValueError):
                ui.api('pick',{'kind':'other'})
            spawn.assert_not_called()
            child=spawn.return_value
            def while_open(*args,**kwargs):
                with self.assertRaises(Busy):
                    ui.api('pick',{'kind':'source'})
                return ('[]',None)
            child.returncode=0
            child.communicate.side_effect=while_open
            self.assertEqual(ui.api('pick',{'kind':'files'}),[])
            spawn.assert_called_once()
            child.communicate.side_effect=[subprocess.TimeoutExpired('chooser',1),('',None)]
            with self.assertRaisesRegex(ValueError,'timed out'):
                ui.api('pick',{'kind':'output'})
            child.kill.assert_called_once()
            self.assertIsNone(ui.picker)
            ui.close()
            with self.assertRaises(Busy):
                ui.api('pick',{'kind':'files'})

    def test_limited_previews_validate_the_tail(self):
        self.icon_source()
        ui=Workspace({})
        v=ui.api('scan',dict(paths=[str(self.src)]))['version']
        opts=dict(iconFile='item.png',convertSlot='4',colourList='#123456\n'*L.COLOURS)
        d=dict(version=v,models=[],settings=opts)
        r=ui.api('preview',d)
        self.assertEqual(len(r['samples']),L.COLOURS)
        self.assertEqual(sum(bool(i['image']) for i in r['samples']),L.SWATCHES)
        opts['colourList']='#123456\n'*L.SWATCHES+',,,,,3'
        self.assertIn('absent',ui.api('preview',d)['problem'])
        opts['colourList']='#123456\n'*(L.SWATCHES+1)
        result=run(ui.lib,[dict(models=[],settings=opts)],str(self.root))
        self.assertEqual(result['results'][0]['colours'],L.SWATCHES+1)

    def test_scene_budgets_and_raster_strips(self):
        scene=Scene(self.lib,['pfh0_robe012'],{})
        expected=scene.paint()
        with patch.object(L,'RASTER_BLOCK_PIXELS',500):
            actual=scene.paint()
            self.assertEqual(actual.image.tobytes(),expected.image.tobytes())
            np.testing.assert_array_equal(actual.plt,expected.plt)
        with patch.object(L,'RASTER_PIXELS',1), self.assertRaises(ValueError):
            scene.paint()
        with patch.object(L,'SCENE_IMAGE_BYTES',1), self.assertRaises(ValueError):
            Scene(self.lib,['pfh0_robe012'],{})
        with patch.object(L,'TRIANGLES',1), self.assertRaisesRegex(ValueError,'triangle'):
            Scene(self.lib,['pfh0_robe039','pfh0_chest077'],{})
        with patch.object(L,'SCENE_IMAGE_BYTES',self.a.nbytes):
            together=Scene(self.lib,['pfh0_robe039','pfh0_chest077'],{})
            self.assertEqual(together.image_bytes,self.a.nbytes)

    def test_large_model_review_and_rescan(self):
        from resources import Resource
        ui=Workspace({})
        def scan():
            return ui.api('scan',dict(paths=[str(self.src)],output=str(self.root)))['version']
        job=dict(models=['pfh0_robe012'],settings=dict(allowLarge=True))
        request=dict(version=scan(),**job)
        original=Resource.read
        def table_only(ref):
            self.assertTrue(ref.name.endswith('.2da'),'Premature model read')
            return original(ref)
        with patch.object(L,'WARN_MODEL_BYTES',len(MODEL)-1):
            with patch.object(Resource,'read',table_only):
                warning=ui.api('preview',request)
                self.assertIn('MiB',warning['large'][0]['reason'])
                self.assertNotIn('image',warning)
                self.assertFalse(ui.approved)
            self.assertIn('image',ui.api('preview',dict(request,decision=warning['review'])))
            self.assertIn('image',ui.api('preview',request))
            self.assertNotIn('review',ui.api('recipe',dict(version=request['version'],jobs=[job])))
            request['version']=scan()
            self.assertIn('review',ui.api('preview',dict(request,decision=warning['review'])))
            with patch.object(L,'MODEL_BYTES',len(MODEL)-1), self.assertRaises(ModelLimit):
                ui.api('preview',request)

    def test_no_background_read_of_large_fx_candidate(self):
        from resources import Resource
        (self.src/'wswls_unknown.mdl').write_bytes(MODEL)
        with patch.object(L,'WARN_MODEL_BYTES',1), patch.object(Resource,'read',side_effect=AssertionError('Oversized background read')):
            self.assertIn('wswls_unknown', Library([str(self.src)]).names)

    def test_geometry_warning_respects_robe_and_hard_limit(self):
        ui=Workspace({})
        v=ui.api('scan',dict(paths=[str(self.src)]))['version']
        d=dict(version=v,models=['pfh0_robe012','pfh0_chest077'],settings={})
        with patch.object(L,'WARN_TRIANGLES',1):
            self.assertIn('image',ui.api('preview',d))
            d['settings']={'ignoreRules':True}
            with patch('studio.Scene.paint',side_effect=AssertionError('Premature render')):
                warning=ui.api('preview',d)
            self.assertIn('2 triangles',warning['large'][0]['reason'])
            with patch.object(L,'TRIANGLES',1),self.assertRaises(ModelLimit):
                ui.api('preview',dict(d,decision=warning['review']))

    def test_preflight_queued_output_and_no_recipe_consent(self):
        ui=Workspace({})
        v=ui.api('scan',dict(paths=[str(self.src)],output=str(self.root)))['version']
        jobs=[dict(models=['pfh0_robe012'],settings={}),dict(models=['pfh0_robe039'],settings={})]
        d=dict(version=v,jobs=jobs,output=str(self.root))
        with patch.object(L,'WARN_VERTICES',2):
            first=ui.api('export',d)
            self.assertEqual(len(first['large']),2)
            self.assertFalse(list(self.root.glob('icon-run-*')))
            r=ui.api('export',dict(d,decision=first['review']))
            self.assertEqual(len(list(self.root.glob('icon-run-*'))),1)
            self.assertTrue(all('outputs' in x for x in r['results']))
            self.assertNotIn(first['review'],(Path(r['path'])/'report.json').read_text())

    def test_reused_node_name_is_not_a_cycle(self):
        # A mesh followed by a dummy bearing the same name.
        model=MODEL+b'node dummy gem\n parent gem\n position 0 1 0\nendnode\n'
        meshes,anchors=parse(model)
        self.assertEqual(len(meshes),1)
        (self.src/'duplicate.mdl').write_bytes(model)
        scene=Scene(Library([str(self.src)]),['duplicate'],{})
        self.assertTrue(any('reuses node names (gem)' in msg for msg in scene.notes))
        np.testing.assert_allclose(anchors['gem'][:3,3],[1,1,0])
        # A root dummy followed by a mesh bearing the same name.
        repeated=MODEL.replace(b'trimesh gem',b'trimesh root').split(b'node dummy torso_g')[0]
        meshes,_=parse(repeated)
        np.testing.assert_allclose(meshes[0].points[0],[0,0,0])
        with self.assertRaisesRegex(ModelReadError,'multiple parents'):
            parse(model+b'node dummy later\n parent gem\nendnode\n')

    def test_specific_model_errors(self):
        cases=[(MODEL.replace(b'0 1 2 1 0 1 2',b'0 1 6 1 0 1 2'),'vertices'),
               (MODEL.replace(b'1 0 1 2 0',b'1 -1 1 2 0'),'texture coordinates'),
               (MODEL.replace(b'parent root',b'parent gone'),'missing parent'),
               (MODEL.rsplit(b'endnode',1)[0],'endnode'),
               (MODEL.replace(b'verts 3',b'verts 88'),'declares'),
               (bytes(4),'header')]
        for data,reason in cases:
            with self.subTest(reason=reason),self.assertRaisesRegex(ModelReadError,reason):
                parse(data)
        # A deliberately empty root remains a legal static node.
        self.assertEqual(parse(b'node dummy root\n parent null\nendnode\n')[0],[])

    def test_named_diagnostic_and_batch_continuation(self):
        (self.src/'invalid.mdl').write_bytes(MODEL.replace(b'0 1 2 1 0',b'0 1 5 1 0'))
        jobs=[dict(models=[name],settings={}) for name in ['invalid','pfh0_robe012']]
        ui=Workspace({})
        v=ui.api('scan',dict(paths=[str(self.src)],output=str(self.root)))['version']
        with self.assertRaisesRegex(ModelReadError,'invalid.mdl.*vertices'):
            ui.api('preview',dict(version=v,**jobs[0]))
        result=ui.api('export',dict(version=v,jobs=jobs,output=str(self.root)))
        self.assertEqual(result['results'][0]['category'],'model read')
        self.assertIn('outputs',result['results'][1])

    def test_portable_recipe_and_report_across_directories(self):
        ui=Workspace({})
        second=self.root/'private-other-name'
        second.mkdir()
        (second/'parts_robe.2da').write_bytes(TABLE.replace(b'12 1',b'12 0'))
        v=ui.api('scan',dict(paths=[str(second),str(self.src)],output=str(self.root)))['version']
        table_name=str(self.src/'parts_robe.2da')
        link=dict(table=table_name,row='12',column='',prefix='pfh0',pattern='')
        job=dict(models=['pfh0_robe012','pfh0_chest077'],settings=dict(robeTable=table_name,links={'pfh0_robe012':link}))
        recipe=ui.api('recipe',dict(version=v,jobs=[job]))
        self.assertNotIn('sources',recipe)
        self.assertNotIn('output',recipe)
        self.assertNotIn(str(self.root),json.dumps(recipe))
        self.assertEqual(recipe['jobs'][0]['settings']['robeTable'],'Source 2 (copy 2) · parts_robe.2da')
        a=ui.api('export',dict(version=v,output=str(self.root),**recipe))
        report=(Path(a['path'])/'report.json').read_text()
        self.assertNotIn('private-other-name',report)
        self.assertNotIn(str(self.root),report)
        self.assertEqual(json.loads(report)['jobs'],recipe['jobs'])
        new1=shutil.copytree(second,self.root/'moved1')
        new2=shutil.copytree(self.src,self.root/'moved2')
        v=ui.api('scan',dict(paths=[str(new1),str(new2)],output=str(self.root)))['version']
        with self.assertRaisesRegex(ValueError,'same order'):
            ui.api('recipe',dict(version=v,jobs=[job],sourceOrder=['wrong.hak']))
        b=ui.api('export',dict(version=v,output=str(self.root),**recipe))
        self.assertEqual(b['results'][0]['hidden'],['pfh0_chest077'])
        self.assertEqual(report,(Path(b['path'])/'report.json').read_text())

    def test_table(self):
        r=table(b'2DA V2.0\nDEFAULT: ****\nlabel ItemClass\n1 "Long sword" WSwLs')
        self.assertEqual(r['1']['label'],'Long sword')
        self.assertEqual(self.lib.candidates(self.lib.default('parts_robe.2da'),'39'),['pfh0_robe039'])
        with self.assertRaises(ValueError):
            table(TABLE+b'39 0 1\n')

    def test_transform(self):
        meshes,anchors=parse(MODEL)
        self.assertEqual(len(meshes),1)
        np.testing.assert_allclose(meshes[0].points[0],[0,0,0])
        np.testing.assert_allclose(anchors['torso_g'],np.eye(4))
        with self.assertRaises(ValueError):
            parse(MODEL.replace(b'parent null',b'parent gem'))

    @unittest.skipUnless(shutil.which('node'),'Node is optional for browser math tests')
    def test_camera_dials_use_screen_axes(self):
        # Run the actual editor math, then check the renderer's output basis.
        page=Path(__file__).with_name('studio.html').read_text(encoding='utf8')
        script=page[page.index('const angleKeys='):page.index('let turns\n')]
        code=script+"""
        const preset={yaw:13,pitch:90,roll:42}
        let c=new CameraTurns(preset)
        const states=[c.orbit]
        for(const [axis,angle] of [['yaw',103],['pitch',180],['roll',132],['yaw',13]]){
          c.adjust(axis,angle)
          states.push(c.orbit)
          c=new CameraTurns({...preset,orbit:JSON.parse(JSON.stringify(c.orbit))})
        }
        for(let i=-180;i<=180;i++)c.adjust('roll',i)
        c.adjust('roll',132)
        states.push(c.orbit)
        console.log(JSON.stringify(states))
        """
        states=json.loads(subprocess.check_output(['node','-e',code],text=True))
        self.assertEqual(states[-2],states[-1])
        self.assertEqual(states[-1]['angles'],[13,180,132])
        for view in ('Front','Blade','Top'):
            cfg=dict(view=view,yaw=13,pitch=90,roll=42,width=195)
            mats=[camera_matrix(validate(dict(cfg,orbit=o))) for o in states]
            # A quarter turn preserves exactly one screen coordinate even
            # when a previous turn was 90 degrees or the blade is widened.
            a,b,c,d,e,_=mats
            for actual,expected in [(b,[a[2],a[1],-a[0]]),(c,[b[0],-b[2],b[1]]),
                                    (d,[c[1],-c[0],c[2]]),(e,[-d[2],d[1],d[0]])]:
                np.testing.assert_allclose(actual,expected,atol=1e-12)

    def test_camera_lock_and_old_scene(self):
        scene=Scene(self.lib,['pfh0_robe039'],dict(x=4,y=-5,zoom=70))
        # The test model has its root at one corner. Move it even farther away.
        scene.meshes[0].points+=[25,-8,10]
        art=scene.paint()
        ppm,x,y,*pivot=art.frame
        self.assertEqual((x,y),(36,59))
        np.testing.assert_allclose(pivot,[26,-8,11])
        scene.cfg['fixed']=[ppm,x+26*ppm,y+11*ppm]
        legacy=scene.paint()
        self.assertEqual(art.image.tobytes(),legacy.image.tobytes())
        scene.cfg['fixed']=legacy.frame
        scene.cfg['orbit']={'q':[0,0,-1,0],'angles':[0,0,180]}
        flipped=scene.paint()
        self.assertFalse(flipped.clipped)
        mat,scale,cx,cy,_=camera(scene.meshes,scene.cfg,*scene.size)
        px,py,_=mat@pivot
        np.testing.assert_allclose([scale,cx+scale*px,cy-scale*py],[ppm,x,y])

    def test_camera_recipe_preview_and_export(self):
        ui=Workspace({})
        v=ui.api('scan',dict(paths=[str(self.src)],output=str(self.root)))['version']
        cfg=dict(roll=30,width=140,orbit=dict(q=[0,.5,0,3**.5/2],angles=[60,0,30]))
        job=dict(models=['pfh0_robe039'],settings=cfg)
        saved=ui.api('recipe',dict(version=v,jobs=[job]))
        self.assertEqual(saved['jobs'],[job])
        preview=ui.api('preview',dict(version=v,**saved['jobs'][0]))
        result=ui.api('export',dict(version=v,output=str(self.root),**saved))
        folder=Path(result['path'])
        self.assertEqual(json.loads((folder/'report.json').read_text())['jobs'],[job])
        with Image.open(folder/'001/ipf_robe039.png') as exported:
            with Image.open(io.BytesIO(base64.b64decode(preview['image'].split(',')[1]))) as image:
                self.assertEqual(exported.tobytes(),image.tobytes())
        for invalid in ([],{},dict(q=[0,0,0,0],angles=[0]*3),dict(q=[0,0,0,1],angles=[0,0,181]),
                        dict(q=[0,0,float('nan'),1],angles=[0]*3)):
            with self.assertRaisesRegex(ValueError,'camera'):
                validate(dict(orbit=invalid))

    def test_live_model_skips_icon_work_and_reports_fit(self):
        ui=Workspace({})
        v=ui.api('scan',dict(paths=[str(self.src)],output=str(self.root)))['version']
        cfg=dict(zoom=80,width=40)
        d=dict(version=v,models=['pfh0_robe039'],settings=cfg)
        start=ui.api('preview',d)['report']
        self.assertEqual(start['zoomScale'],1)
        cfg['orbit']=dict(q=[0,0,-.5**.5,.5**.5],angles=[0,0,90])
        with patch.object(Scene,'paint',side_effect=AssertionError('icon')), \
             patch.object(Scene,'originals',side_effect=AssertionError('originals')), \
             patch('icon_studio.variants',side_effect=AssertionError('swatches')):
            live=ui.api('model',d)
        self.assertEqual(set(live),{'model','zoomScale'})
        with Image.open(io.BytesIO(base64.b64decode(live['model'].split(',')[1]))) as image:
            self.assertEqual(image.size,(128,256))
            self.assertIsNotNone(image.getbbox())
        final=ui.api('preview',d)['report']
        self.assertLess(live['zoomScale'],1)
        self.assertAlmostEqual(live['zoomScale'],final['frame'][0]/start['frame'][0])
        self.assertEqual(final['zoomScale'],live['zoomScale'])
        cfg['zoom']=30/live['zoomScale']
        adjusted=ui.api('preview',d)['report']
        self.assertAlmostEqual(80*adjusted['frame'][0]/start['frame'][0],30)
        cfg['fixed']=adjusted['frame']
        cfg.pop('orbit')
        locked=ui.api('model',d)
        self.assertAlmostEqual(locked['zoomScale']*cfg['zoom'],30)
        for invalid in [float('inf'),float('nan'),4.99,500.01]:
            with self.assertRaisesRegex(ValueError,'zoom'):
                validate(dict(zoom=invalid))

    def test_inspection_view_matches_live_pose_and_preserves_icon(self):
        self.icon_source()
        ui=Workspace({})
        v=ui.api('scan',dict(paths=[str(self.src)]))['version']
        for name,size in [('wswls_m_001',(256,256)),('pfh0_robe039',(128,256))]:
            opts=dict(roll=21,style='Soft',samples=2)
            data=dict(version=v,models=[name],settings=opts)
            initial=ui.api('preview',dict(data,includeModel=True))
            moving=ui.api('model',data)
            self.assertEqual(initial['model'],moving['model'])
            with Image.open(io.BytesIO(base64.b64decode(initial['model'].split(',')[1]))) as im:
                self.assertEqual(im.size,size)
            with patch('icon_studio.render',side_effect=AssertionError('duplicate model pass')):
                settled=ui.api('preview',dict(data,includeModel=False))
            self.assertIsNone(settled['model'])
            self.assertEqual(settled['image'],initial['image'])
            self.assertEqual(settled['report'],initial['report'])
            self.assertNotIn('includeModel',initial['report']['settings'])
            with Image.open(io.BytesIO(base64.b64decode(initial['image'].split(',')[1]))) as im:
                self.assertEqual(im.size,(64,64) if name.startswith('w') else (64,128))
        flat=ui.api('preview',dict(version=v,models=[],settings=dict(iconFile='item.png'),includeModel=True))
        self.assertIsNone(flat['model'])
        self.assertTrue(flat['image'])

    def test_actual_size_icon_matches_selected_export(self):
        ui=Workspace({})
        output=str(self.root)
        v=ui.api('scan',dict(paths=[str(self.src)],output=output))['version']
        model=None
        for fmt in ('PNG','PLT','DDS'):
            with self.subTest(format=fmt):
                job=dict(models=['wswls_m_001'],settings=dict(roll=17,format=fmt))
                reply=ui.api('preview',dict(version=v,includeModel=True,**job))
                self.assertEqual(reply['previewFormat'],fmt)
                if model is None:
                    model=reply['model']
                self.assertEqual(reply['model'],model)
                saved=ui.api('export',dict(version=v,output=output,jobs=[job]))
                item=saved['results'][0]
                self.assertNotIn('error',item)
                stem=Path(saved['path'])/'001'/item['name']
                with Image.open(stem.with_suffix('.png')) as png:
                    expected=np.array(png)
                if fmt=='DDS':
                    dds=rgba_pixels(stem.with_suffix('.dds').read_bytes(),'dds')[::-1]
                    self.assertFalse(np.array_equal(expected,dds))
                    expected=dds
                elif fmt=='PLT':
                    slots=plt_pixels(stem.with_suffix('.plt').read_bytes())[::-1]
                    expected=np.array(colorize(slots,item['settings']['dyes']))
                with Image.open(io.BytesIO(base64.b64decode(reply['image'].split(',')[1]))) as icon:
                    np.testing.assert_array_equal(np.array(icon),expected)
        # An invalid DDS canvas still needs a preview for fixing the settings.
        bad=ui.api('preview',dict(version=v,models=['pfh0_robe039'],settings=dict(format='DDS')))
        self.assertEqual(bad['previewFormat'],'PNG')
        self.assertEqual(bad['report']['size'],(64,128))

    @unittest.skipUnless(shutil.which('node'),'Node is optional for editor timing tests')
    def test_model_moves_while_icon_waits_for_idle(self):
        page=Path(__file__).with_name('studio.html').read_text(encoding='utf8')
        logic=page[page.index('const ICON_IDLE_MS='):page.index('function mapping()')]
        # Drive the real scheduling code with a fake clock and a minimal view.
        script="""
        const assert=require('node:assert/strict')
        let now=0,timer,serial=0,report={},pending=new Map(),calls=[]
        const reads=new Map(),models=['sword'],hero={},actual={},performance={now:()=>now}
        function $(id){assert.ok(['hero','actual'].includes(id));return id==='hero'?hero:actual}
        function setTimeout(fn,delay){pending.set(fn,now+delay);return fn}
        function clearTimeout(fn){pending.delete(fn)}
        async function advance(ms){
         now+=ms
         for(const [fn,when] of pending)if(when<=now){pending.delete(fn);await fn()}
        }
        function update(){} function allow(){} function job(){} function displayZoom(){}
        function txt(id){assert.ok(['status','iconStatus'].includes(id))}
        let missFrame=false
        async function latest(action,data){
         calls.push(action==='preview'?[action,now,data.includeModel]:[action,now])
         return action==='model'&&!missFrame?{model:'pose'+now}:null
        }
        """+logic+"""
        ;(async()=>{
         schedule(220,true);await advance(0)
         assert.equal(hero.src,'pose0')
         await advance(750);schedule(220,true);await advance(0)
         assert.equal(hero.src,'pose750')
         await advance(999)
         assert.equal(report,null)
         assert.deepEqual(calls,[['model',0],['model',750]])
         await advance(1);await advance(2500)
         assert.deepEqual(calls.slice(2),[['preview',1750,false]])
         showPreviewImages({image:'small',model:null})
         assert.equal(hero.src,'pose750')
         assert.equal(actual.src,'small')
         missFrame=true
         schedule(220,true);await advance(0);await advance(1000)
         assert.deepEqual(calls.at(-1),['preview',5250,true])
         showPreviewImages({model:'last pose',image:'finished'})
         assert.equal(hero.src,'last pose')
         assert.equal(actual.src,'finished')
         models.length=0
         showPreviewImages({model:null,image:'flat'})
         assert.equal(hero.src,'flat')
        })().catch(e=>{console.error(e);process.exitCode=1})
        """
        subprocess.run(['node','-e',script],check=True)

    def test_plt(self):
        np.testing.assert_array_equal(plt_pixels(encode_plt(self.a))[::-1],self.a)
        with self.assertRaises(ValueError):
            plt_pixels(encode_plt(self.a)[:-1])
        a=Scene(self.lib,['pfh0_robe012'],{'style':'Texture'}).paint()
        b=Scene(self.lib,['pfh0_robe012'],{'style':'Texture','dyes':['#ffffff']*10}).paint()
        self.assertFalse(a.clipped)
        np.testing.assert_array_equal(a.plt,b.plt)
        self.assertNotEqual(a.image.tobytes(),b.image.tobytes())
        self.assertLess(a.plt[40,32,0],a.plt[84,32,0])

    def test_dds(self):
        im=Image.new('RGBA',(64,64))
        im.paste((245,90,0,255),(7,3,30,19))
        with patch('subprocess.run',side_effect=AssertionError('Unexpected external encoder')):
            data,tga=pair(im)
        self.assertEqual(struct.unpack('<4If',data[:20]),(64,64,4,4096,1.))
        self.assertEqual(len(data),5508)
        pos=20
        for w in (64,32,16,8,4,2,1):
            n=max(4,w)**2
            mip=rgba_pixels(struct.pack('<4If',w,w,4,n,1.)+data[pos:pos+n],'dds')
            self.assertEqual(mip.shape,(w,w,4))
            pos+=n
        a=rgba_pixels(data,'dds')[::-1]
        self.assertEqual(int(a[9,12,3]),255)
        self.assertEqual(int(a[54,12,3]),0)
        self.assertEqual(tga[2],10)
        self.assertEqual(Image.open(io.BytesIO(tga)).getpixel((0,0)),(255,255,255,255))
    def test_rules(self):
        names=['pfh0_robe012','pfh0_chest077']
        self.assertEqual(Scene(self.lib,names,{}).hidden,names[1:])
        self.assertEqual(Scene(self.lib,names,{'ignoreRules':True}).hidden,[])
        self.assertEqual(Scene(self.lib,['pfh0_robe039',names[1]],{}).hidden,[])

    def test_archive(self):
        p=self.root/'test.hak'
        p.write_bytes(struct.pack('<8s8x4I128x',b'HAK V1.0',1,0,160,184)+
                     struct.pack('<16sIHHII',b'Charm',0,2002,0,192,len(MODEL))+MODEL)
        lib=Library([str(p)])
        self.assertEqual(lib.files['charm.mdl'][0].read(),MODEL)
        p.write_bytes(p.read_bytes()[:-2])
        with self.assertRaises(ValueError):
            Library([str(p)])

    def test_missing_texture_preview_and_export(self):
        (self.src/'crossbow.mdl').write_bytes(MODEL.replace(b'bitmap cloth',b'bitmap weaponstex'))
        ui=Workspace({})
        scan=dict(paths=[str(self.src)],output=str(self.root))
        v=ui.api('scan',scan)['version']
        opts=dict(style='Texture',convertSlot='4',cutoff=255)
        job=dict(models=['crossbow'],settings=opts)
        preview=ui.api('preview',dict(version=v,**job))
        live=ui.api('model',dict(version=v,**job))
        for uri in (preview['image'],live['model']):
            with Image.open(io.BytesIO(base64.b64decode(uri.split(',')[1]))) as im:
                self.assertEqual(im.getpixel((im.width//2,im.height//2)),(255,255,255,255))
                self.assertEqual(im.getpixel((0,0))[3],0)
        report=preview['report']
        self.assertEqual(report['missingTextures'],['weaponstex'])
        self.assertFalse(report['canPLT'])
        self.assertIn('crossbow / gem',report['notes'][0])
        self.assertIn('opaque white',report['notes'][0])
        self.assertFalse(any('weaponstex' in key for key in report['inputs']))
        out=ui.api('export',dict(version=v,output=str(self.root),jobs=[job]))
        directory=Path(out['path'])
        result=json.loads((directory/'report.json').read_text())['results'][0]
        self.assertEqual(result['missingTextures'],report['missingTextures'])
        self.assertEqual(result['notes'],report['notes'])
        with Image.open(directory/'001'/'icrossbow.png') as im:
            self.assertEqual(im.getpixel((32,32)),(255,255,255,255))
        opts['texture']='cloth.plt'
        fixed=ui.api('preview',dict(version=v,**job))['report']
        self.assertEqual(fixed['missingTextures'],[])
        self.assertTrue(fixed['canPLT'])
        opts['texture']=''
        Image.new('RGBA',(2,2),'red').save(self.src/'weaponstex.png')
        v=ui.api('scan',scan)['version']
        found=ui.api('preview',dict(version=v,**job))['report']
        self.assertFalse(found['missingTextures'])
        self.assertIn('Source 1 · weaponstex.png',found['inputs'])

    def test_missing_texture_keeps_dye_work_for_rescan(self):
        ui=Workspace({})
        scan=dict(paths=[str(self.src)],output=str(self.root))
        v=ui.api('scan',scan)['version']
        job=dict(models=['wswls_m_001'],settings={'format':'PLT'})
        ready=ui.api('preview',dict(version=v,**job))
        job['settings']['paint']=dict(signature=ready['signature'],pixels={})
        path=self.src/'cloth.plt'
        data=path.read_bytes()
        path.unlink()
        v=ui.api('scan',scan)['version']
        fallback=ui.api('preview',dict(version=v,**job))
        self.assertTrue(fallback['image'])
        self.assertIn('cloth',fallback['problem'])
        self.assertIsNone(fallback['signature'])
        self.assertEqual(fallback['report']['settings']['paint'],job['settings']['paint'])
        flat=dict(models=job['models'],settings={})
        batch=ui.api('export',dict(version=v,output=str(self.root),jobs=[job,flat]))
        self.assertIn('cloth',batch['results'][0]['error'])
        self.assertEqual(batch['results'][1]['missingTextures'],['cloth'])
        self.assertTrue((Path(batch['path'])/'002'/'iwswls_m_001.png').is_file())
        path.write_bytes(data)
        v=ui.api('scan',scan)['version']
        restored=ui.api('preview',dict(version=v,**job))
        self.assertEqual(restored['problem'],'')
        self.assertEqual(restored['signature'],ready['signature'])

    def test_missing_texture_only_affects_unresolved_meshes(self):
        extra=MODEL[MODEL.index(b'node trimesh'):MODEL.index(b'node dummy torso_g')]
        model=MODEL.replace(b'bitmap cloth',b'bitmap red')
        for i in (1,2):
            model+=extra.replace(b'gem',f'part{i}'.encode()).replace(b'bitmap cloth',f'position {i*3} 0 0\n materialname absent'.encode())
        (self.src/'sample.mdl').write_bytes(model)
        (self.src/'absent.mtr').write_text('texture0 missingart\n')
        Image.new('RGBA',(2,2),'red').save(self.src/'red.png')
        scene=Scene(Library([str(self.src)]),['sample'],dict(style='Texture'))
        art=scene.paint()
        report=scene.report(art)
        self.assertEqual(report['missingTextures'],['missingart'])
        self.assertEqual(len(report['notes']),1)
        for node in ('part1','part2'):
            self.assertIn(node,report['notes'][0])
        self.assertIs(scene.meshes[1].texture,scene.meshes[2].texture)
        colours=set(map(tuple,np.asarray(art.image).reshape(-1,4)))
        self.assertIn((255,0,0,255),colours)
        self.assertIn((255,255,255,255),colours)

    def test_missing_texture_distinct_from_no_texture_and_decode_error(self):
        (self.src/'plain.mdl').write_bytes(MODEL.replace(b'bitmap cloth',b'bitmap null\n diffuse 0 1 0'))
        (self.src/'broken.plt').write_bytes(b'not a PLT')
        lib=Library([str(self.src)])
        plain=Scene(lib,['plain'],dict(style='Texture'))
        self.assertEqual(plain.paint().image.getpixel((32,32)),(0,255,0,255))
        self.assertFalse(plain.missing_textures)
        self.assertIsNotNone(Scene(lib,['plain'],dict(convertSlot=4)).paint().plt)
        stale=Scene(lib,['plain'],dict(texture='gone.dds'))
        self.assertEqual(stale.report(stale.paint())['missingTextures'],['gone.dds'])
        with self.assertRaisesRegex(ValueError,'Expected a PLT'):
            Scene(lib,['plain'],dict(texture='broken.plt'))
        with self.assertRaisesRegex(ValueError,'Missing resource'):
            Scene(lib,[],dict(iconFile='gone.png'))

    def test_texture_lookup(self):
        for name in ('CLOTH.DDS','Cloth.png','cloth.TGA','a_cloth_a.png','cloth.mtr','other.png'):
            (self.src/name).write_bytes(b'lookup must not decode these')
        ui=Workspace({})
        v=ui.api('scan',dict(paths=[str(self.src)]))['version']
        def search(query):
            return ui.api('textures',dict(version=v,query=query))
        def names(query):
            return [m['name'] for m in search(query)['matches']]
        with patch('resources.Resource.read',side_effect=AssertionError('Search read pixels')):
            self.assertEqual(names('  CLOth '),['cloth.plt','cloth.dds','cloth.tga','cloth.png','a_cloth_a.png'])
            self.assertEqual(names('oTH.dDs'),['cloth.dds'])
            self.assertEqual(names('.png'),['a_cloth_a.png','cloth.png','other.png'])
            self.assertEqual(names('notfound'),[])
            self.assertEqual(names(''),['a_cloth_a.png','cloth.dds','cloth.plt','cloth.png','cloth.tga','other.png'])
            with patch.object(L,'ICON_MATCHES',2):
                self.assertEqual(names('cloth'),['cloth.plt','cloth.dds'])
                self.assertTrue(search('cloth')['more'])
                self.assertFalse(search('.dds')['more'])
                self.assertEqual(names('cloth.png'),['cloth.png'])
        for bad in (None,'x'*(L.QUERY_CHARS+1)):
            with self.assertRaisesRegex(ValueError,'characters'):
                search(bad)
        ui.api('scan',dict(paths=[str(self.src/'cloth.plt')]))
        with self.assertRaisesRegex(ValueError,'Sources changed'):
            search('cloth')

    def test_texture_override_priority_and_recipe(self):
        loose=self.src/'blue.plt'
        loose.write_bytes(encode_plt(self.a))
        hak=self.root/'dyes.hak'
        data=encode_plt(self.a+1)
        hak.write_bytes(struct.pack('<8s8x4I128x',b'HAK V1.0',1,0,160,184)+
                        struct.pack('<16sIHHII',b'Blue',0,6,0,192,len(data))+data)
        ui=Workspace({})
        for first,second,expected,source in [(hak,self.src,data,'Source 1 · dyes.hak'),
                                             (self.src,hak,loose.read_bytes(),'Source 1')]:
            v=ui.api('scan',dict(paths=[str(first),str(second)]))['version']
            r=ui.api('textures',dict(version=v,query='Blu'))
            label=source if first==hak else source+' · Loose file'
            self.assertEqual(r,dict(matches=[dict(name='blue.plt',source=label,copies=2)],more=False))
            job=dict(models=['pfh0_robe012'],settings=dict(texture=r['matches'][0]['name']))
            saved=ui.api('recipe',dict(version=v,jobs=[job]))
            self.assertEqual(saved['jobs'],[job])
            self.assertNotIn(str(self.root),json.dumps(saved))
            preview=ui.api('preview',dict(version=v,**saved['jobs'][0]))
            self.assertIn(source+' · blue.plt',preview['report']['inputs'])
            scene=Scene(ui.lib,job['models'],job['settings'])
            np.testing.assert_array_equal(scene.meshes[0].texture,plt_pixels(expected))
            default=Scene(ui.lib,job['models'],dict(texture=''))
            self.assertIn('cloth.plt',[key.split(' · ')[-1] for key in default.used])

    def test_duplicates(self):
        other=self.root/'parts_robe.2da'
        other.write_bytes(TABLE.replace(b'12 1',b'12 0'))
        lib=Library([str(other),str(self.src)])
        self.assertEqual(len(lib.tables),2)
        names=['pfh0_robe012','pfh0_chest077']
        self.assertFalse(Scene(lib,names,{}).hidden)
        self.assertTrue(Scene(lib,names,{'robeTable':lib.tables[1].origin}).hidden)
        link=dict(table=lib.tables[1].origin,row='12',pattern='',prefix='pfh0',column='')
        self.assertTrue(Scene(lib,names,{'links':{names[0]:link}}).hidden)

    def test_batch(self):
        jobs=[{'models':['pfh0_robe012'],'settings':{'format':'PLT'}},
              {'models':['no_such_model'],'settings':{}},
              {'models':['pfh0_robe039'],'settings':{'zoom':200}},
              {'models':['pfh0_robe039'],'settings':{'stem':'../bad'}}]
        r=run(self.lib,jobs,str(self.root))
        self.assertIn('outputs',r['results'][0])
        self.assertTrue(all('error' in x for x in r['results'][1:]))
        self.assertTrue((Path(r['path'])/'review.png').exists())
        r2=run(self.lib,jobs,str(self.root),lambda i,n:i<=1)
        self.assertTrue(r2['cancelled'])
        self.assertNotEqual(r2['path'],r['path'])

    def test_mapping(self):
        ui=Workspace({})
        scan=ui.api('scan',{'paths':[str(self.src)]})
        opts=dict(table=scan['tables'][0]['source'],version=scan['version'],start=12,end=39,column='',pattern='',filter='',prefix='pfh0')
        result=ui.api('range',opts)
        self.assertEqual(len(result['missing']),26)
        self.assertEqual(result['todo'],[['pfh0_robe012','12'],['pfh0_robe039','39']])
        with self.assertRaises(ValueError):
            ui.api('find',dict(opts,version=-1,row='39'))

    def test_rows_respect_source_and_prefix(self):
        other=self.root/'parts_robe.2da'
        other.write_text('2DA V2.0\n\nCOST AC\n12 **** ****\n39 0 ****\n40 0 1\n')
        (self.src/'pmh0_robe040.mdl').write_bytes(MODEL)
        ui=Workspace({})
        scan=ui.api('scan',{'paths':[str(other),str(self.src)]})
        opts=dict(version=scan['version'],table=scan['tables'][0]['source'],column='',pattern='',prefix='pfh0')
        valid=lambda: [k for k,_,reason in ui.api('rows',opts)['rows'] if not reason]
        self.assertEqual(valid(),['39'])
        self.assertEqual(ui.api('rows',opts)['rows'][0][2],'empty row')
        opts['prefix']='pmh0'
        self.assertEqual(valid(),['40'])
        opts.update(prefix='pfh0',table=scan['tables'][1]['source'])
        self.assertEqual(valid(),['12','39'])
        r=ui.api('range',dict(opts,start='12',end='39',filter='',availableOnly=True))
        self.assertEqual(r['missing'],[])
        self.assertEqual(r['todo'],[['pfh0_robe012','12'],['pfh0_robe039','39']])
        with self.assertRaises(ValueError):
            ui.api('range',dict(opts,start='11',end='39',filter='',availableOnly=True))

    def test_prefixes_match_the_row_and_preserve_multi_digit_codes(self):
        for name in ['pfh84_robe012','pmh0_robe012','pfe0_robe039','pfd0_chest012','pfh0_robe0120']:
            (self.src/(name+'.mdl')).write_bytes(MODEL)
        (self.src/'pmh2_robe012.plt').write_bytes(encode_plt(self.a))
        other=self.root/'parts_robe.2da'
        other.write_text('2DA V2.0\n\ncost\n12 ****\n39 0\n')
        ui=Workspace({})
        scan=ui.api('scan',{'paths':[str(other),str(self.src)]})
        options=dict(version=scan['version'],table=scan['tables'][1]['source'],column='',pattern='',prefix='pfh0')
        expected={'12':['pfh0','pfh84','pmh0'],'39':['pfe0','pfh0']}
        self.assertEqual(ui.api('rows',options)['prefixes'],expected)
        self.assertEqual(ui.api('rows',dict(options,pattern='{prefix}_robe{number}.mdl'))['prefixes'],expected)
        self.assertIsNone(ui.api('rows',dict(options,column='hidebelt'))['prefixes'])
        self.assertIsNone(ui.api('rows',dict(options,pattern='pmh0_robe{number}'))['prefixes'])
        options.update(prefix='pfh84')
        self.assertEqual(ui.api('find',dict(options,row='12',filter=''))['matches'],[['pfh84_robe012',True]])
        self.assertEqual(ui.api('range',dict(options,start='12',end='12',filter='',availableOnly=True))['todo'],
                         [['pfh84_robe012','12']])
        self.assertEqual(ui.api('rows',dict(options,table=scan['tables'][0]['source']))['prefixes'],
                         {'39':['pfe0','pfh0']})

    def test_body_prefix_union_for_paired_parts(self):
        t=self.src/'parts_hand.2da'
        t.write_text('2DA V2.0\n\ncost\n1 0\n2 0\n')
        for name in ['pfh0_handl001','pfh0_handr001','pme2_handr001','pmh0_handl002']:
            (self.src/(name+'.mdl')).write_bytes(MODEL)
        lib=Library([str(self.src)])
        r=lib.row_options(str(t))
        self.assertEqual(r['prefixes'],{'1':['pfh0','pme2'],'2':['pmh0']})
        self.assertEqual(r['rows'][1][2],'other bodies')

    def test_column_and_pattern(self):
        t=self.root/'foo.2da'
        t.write_text('2DA V2.0\n\npart alt\n12 **** unknown\n88 pfh0_chest077 ****\n39 **** ****\n')
        lib=Library([str(t),str(self.src)])
        def valid(**kw):
            r=lib.row_options(str(t),**kw)
            return [k for k,_,reason in r['rows'] if not reason]
        self.assertEqual(valid(),[])
        self.assertEqual(valid(column='part'),['88'])
        self.assertEqual(valid(pattern='{part}.mdl'),['88'])
        self.assertEqual(valid(pattern='{prefix}_robe{number}'),['12'])
        self.assertEqual(valid(pattern='{unknown}'),[])
        self.assertEqual(valid(pattern='{prefix}#'),[])

    def test_weapon_effects_in_search_and_range(self):
        (self.src/'baseitems.2da').write_text('2DA V2.0\n\nlabel itemclass\n0 sword WSwSs\n')
        (self.src/'iprp_visualfx.2da').write_text('2DA V2.0\n\nlabel ModelSuffix\n0 Lightning EleCt\n')
        emitter=b'node emitter spark\n parent root\nendnode\n'
        for n,blob in {
                'wswss_fxelect':MODEL,
                'wswss_fxcustom':MODEL+emitter,
                'wswss_mb':MODEL.replace(b'bitmap cloth',b'bitmap blur_01'),
                'wswss_blur':MODEL,
                'wswss_flame':MODEL.split(b'node trimesh')[0]+emitter,
                'wswss_b_011':MODEL+emitter,
                'wswss_m_000':MODEL.split(b'node trimesh')[0],
                'wswss_note':b'not a model'
        }.items():
            (self.src/(n+'.mdl')).write_bytes(blob)
        ui=Workspace({})
        v=ui.api('scan',dict(paths=[str(self.src)]))['version']
        query=dict(version=v,table=ui.lib.default('baseitems.2da'),row='0',column='',prefix='',pattern='',filter='')
        effects={'wswss_fxelect','wswss_mb','wswss_flame'}
        self.assertEqual(set(ui.lib.weapon_fx),effects)
        shown={'wswss_fxcustom','wswss_blur','wswss_b_011','wswss_m_000','wswss_note'}
        hidden=ui.api('find',query)
        self.assertEqual(hidden['fxCount'],3)
        self.assertEqual({n for n,ok in hidden['matches'] if ok},shown)
        all_models=ui.api('find',dict(query,table='',filter='wswss_fx'))
        self.assertEqual(all_models['matches'],[['wswss_fxcustom',True]])
        debug=ui.api('find',dict(query,showFX=True))
        self.assertEqual(set(debug['fx']),effects)
        self.assertEqual(debug['total'],8)
        selected=ui.api('range',dict(query,start='0',end='0',availableOnly=True,showFX=True))
        self.assertEqual({n for n,row in selected['todo']},shown)
        with self.assertRaisesRegex(ValueError,'weapon effect'):
            Scene(ui.lib,['wswss_flame'],{})
        # Opening an explicit pre-existing recipe still resolves its source link.
        scene=Scene(ui.lib,['wswss_fxelect'],dict(links={'wswss_fxelect':query}))
        self.assertTrue(scene.paint().image.getbbox())

    def test_weapon_effects_without_suffix_table(self):
        (self.src/'wswss_fxnew.mdl').write_bytes(MODEL)
        (self.src/'wswss_fxtest.mdl').write_bytes(
            MODEL.split(b'node trimesh')[0]+b'node emitter trail\n parent root\nendnode\n')
        lib=Library([str(self.src)])
        self.assertIn('wswss_fxnew',lib.candidates('',''))
        self.assertNotIn('wswss_fxtest',lib.candidates('',''))
        self.assertIn('wswss_fxtest',lib.candidates('','',include_fx=True))

    def test_itemclass(self):
        t=self.root/'baseitems.2da'
        t.write_text('2DA V2.0\n\nlabel itemclass\n0 sword WSwLs\n1 thing WSw\n2 blank ****\n')
        lib=Library([str(t),str(self.src)])
        self.assertEqual(lib.candidates(str(t),'0'),['wswls_m_001'])
        self.assertEqual([k for k,_,reason in lib.row_options(str(t))['rows'] if not reason],['0'])

    def icon_source(self):
        p=self.src/'item.png'
        im=Image.new('RGBA',(64,64))
        im.putpixel((3,2),(255,255,255,255))
        im.putpixel((3,3),(175,175,175,255))
        im.putpixel((4,3),(175,175,175,30))
        im.save(p)
        return p

    def test_colour_list_saves_only_under_applied_output(self):
        ui=Workspace({})
        scan=dict(paths=[str(self.src)])
        text='96\n27\n104\n,,,#0099bb,,\n'
        data=dict(version=ui.api('scan',scan)['version'],colourList=text,output=str(self.root))
        with self.assertRaisesRegex(ValueError,'output folder'):
            ui.api('save-list',data)
        version=ui.api('scan',dict(scan,output=str(self.root)))['version']
        with self.assertRaisesRegex(ValueError,'Sources changed'):
            ui.api('save-list',data)
        data['version']=version
        with self.assertRaisesRegex(ValueError,'output folder'):
            ui.api('save-list',dict(data,output=str(self.src)))
        for invalid in ('   ','256','=123', '1\n'*(L.COLOURS+1),'9'+' '*L.COLOUR_BYTES):
            with self.assertRaises(ValueError):
                ui.api('save-list',dict(data,colourList=invalid))
        folder=self.root/'colour-lists'
        self.assertFalse(folder.exists())
        with patch('icon_studio.time.strftime',return_value='20261225-121212'):
            first=ui.api('save-list',data)['path']
            second=ui.api('save-list',dict(data,colourList='0'))['path']
        self.assertNotEqual(first,second)
        self.assertTrue(first.startswith('colour-lists/') and first.endswith('.csv'))
        self.assertEqual((self.root/first).read_bytes(),text.encode())
        self.assertEqual((self.root/second).read_bytes(),b'0')
        self.assertFalse(list(self.src.glob('*.csv')))

    def test_colour_list_rejects_redirected_folder(self):
        ui=Workspace({})
        v=ui.api('scan',dict(paths=[str(self.src)],output=str(self.root)))['version']
        try:
            (self.root/'colour-lists').symlink_to(self.src,target_is_directory=True)
        except OSError:
            self.skipTest('Directory symlinks unavailable')
        with self.assertRaisesRegex(ValueError,'regular colour-lists'):
            ui.api('save-list',dict(version=v,output=str(self.root),colourList='96'))
        self.assertFalse(list(self.src.glob('*.csv')))

    def test_art_targets_and_sources(self):
        (self.src/'spells.2da').write_text('2DA V2.0\n\nLabel IconResRef\n1 Power is_power\n2 Empty ****\n')
        (self.src/'feat.2da').write_text('2DA V2.0\n\nLabel Icon\n22 Power ife_power\n')
        im=Image.new('RGB',(32,32))
        im.putpixel((0,0),(211,15,25))
        im.save(self.src/'is_power.tga')
        im.save(self.src/'is_power.png')
        ui=Workspace({})
        v=ui.api('scan',dict(paths=[str(self.src)]))['version']
        for target,ref in [('Spells and powers','is_power'),('Feats','ife_power')]:
            hit=ui.api('art-rows',dict(version=v,target=target,query='power'))
            self.assertEqual([x['ref'] for x in hit['rows']],[ref])
            self.assertEqual(hit['rows'][0]['files'],['is_power.tga','is_power.png'] if ref=='is_power' else [])
        img=ui.api('art-image',dict(version=v,name='is_power.tga'))
        self.assertEqual(img['bits'],24)
        with Image.open(io.BytesIO(base64.b64decode(img['image'].split(',')[1]))) as decoded:
            self.assertEqual(decoded.convert('RGB').tobytes(),im.tobytes())
        with self.assertRaises(ValueError):
            ui.api('art-image',dict(version=v,name='../is_power.tga'))

    def test_art_extra_formats(self):
        ui=Workspace({})
        im=Image.new('RGB',(32,32),(245,16,16))
        im.paste((15,16,245),(0,16,32,32))
        def read(ext,raw):
            result=ui.api('art-import',dict(ext=ext,data=base64.b64encode(raw).decode()))
            with Image.open(io.BytesIO(base64.b64decode(result['image'].split(',')[1]))) as preview:
                self.assertEqual(preview.size,im.size)
                self.assertGreater(preview.getpixel((8,4))[0],210)
                self.assertGreater(preview.getpixel((8,24))[2],210)
                return preview.getpixel((0,0))
        for ext,fmt in [('bmp','BMP'),('gif','GIF'),('tif','TIFF'),('tiff','TIFF'),
                        ('ico','ICO'),('pcx','PCX'),('qoi','QOI'),('jfif','JPEG')]:
            with self.subTest(ext=ext):
                buf=io.BytesIO()
                options=dict(save_all=True,append_images=[Image.new('RGB',im.size)]) if fmt in ('GIF','TIFF') else {}
                source=im.copy()
                if fmt in ('ICO','TIFF','QOI'):
                    source=im.convert('RGBA')
                    source.putpixel((0,0),(0,0,0,0))
                source.save(buf,fmt,**options)
                if source.mode=='RGBA':
                    self.assertEqual(read(ext,buf.getvalue())[3],0)
                else:
                    read(ext,buf.getvalue())
        header=struct.pack('>4sH6xHIIHHIIIH',b'8BPS',1,3,32,32,8,3,0,0,0,0)
        read('psd',header+b''.join(channel.tobytes() for channel in im.split()))
        for ext,data in [('svg',b'<svg/>'),('psd',b'invalid'),('bmp',bytes(2_800_001))]:
            with self.assertRaises(ValueError):
                read(ext,data)

    def test_art_safe_output(self):
        ui=Workspace({})
        v=ui.api('scan',dict(paths=[str(self.src)],output=str(self.root)))['version']
        rgba=bytes([100,200,56,255])*1023+bytes([127,12,99,241])
        job=dict(name='is_example',target='Spells and powers',width=32,height=32,bits=32,
                 version=v,pixels=base64.b64encode(rgba).decode())
        data=base64.b64decode(ui.api('art-export',job)['download'])
        self.assertEqual((data[2],data[16],data[17]),(2,32,8))
        with Image.open(io.BytesIO(data)) as im:
            self.assertEqual(im.tobytes(),rgba)
        for bad in [dict(name='../x'),dict(name='con'),dict(name='a'*17),dict(bits=24),
                    dict(width=64),dict(pixels=''),dict(output=str(self.src)),dict(bits=16),
                    dict(pixels=base64.b64encode(bytes(4096)).decode())]:
            with self.assertRaises(ValueError):
                ui.api('art-export',dict(job,**bad))
        job.update(output=str(self.root),bits=24,pixels=base64.b64encode(rgba[:-1]+b'\xff').decode())
        p=self.root/ui.api('art-export',job)['path']
        self.assertEqual(p.read_bytes()[16:18],bytes([24,0]))
        self.assertNotEqual(p,self.root/ui.api('art-export',job)['path'])

    def test_original_dyes_follow_active_palette_midtone(self):
        (self.src/'ipf_robe039.plt').write_bytes(encode_plt(self.a))
        override=self.root/'override'
        override.mkdir()
        colours=np.zeros((3,256,4),np.uint8)
        colours[:,175,:3]=[[0,0,0],[253,150,80],[254,120,40]]
        colours[:,:,3]=255
        Image.fromarray(colours).save(self.src/'pal_cloth01.tga')
        Image.fromarray(colours[::-1]).save(override/'pal_cloth01.tga')
        (self.src/'pal_leath01.tga').write_bytes(b'bad palette')
        ui=Workspace({})
        def preview(paths,tint):
            v=ui.api('scan',dict(paths=list(map(str,paths))))['version']
            return ui.api('preview',dict(version=v,models=['pfh0_robe039'],settings=dict(dyes=[tint]*10)))
        a=preview([self.src],'#fe7828')
        self.assertEqual(a['dyeRows'],{4:dict(row=2,exact=True)})
        b=preview([override,self.src],'#fe7828')
        self.assertEqual(b['dyeRows'],{4:dict(row=0,exact=True)})
        self.assertEqual(a['original'],b['original'])
        self.assertEqual(a['image'],b['image'])
        c=preview([self.src],'#fc9650')
        self.assertEqual(c['dyeRows'],{4:dict(row=1,exact=False)})
        self.assertEqual(len(c['report']['originals'][0]['slots']),4)

    def test_original_slots_survive_conversion_and_paint(self):
        p=self.icon_source()
        pixels=np.zeros((64,64,2),np.uint8)
        pixels[:]=[255,3]  # Unused slot in transparent pixels must not appear.
        pixels[0,3]=[100,0]
        pixels[1,3]=[0,5]
        pixels[2,3]=[160,7]
        pixels[3,3]=[130,7]
        (self.src/'robe.plt').write_bytes(encode_plt(pixels))
        ui=Workspace({})
        v=ui.api('scan',dict(paths=[str(self.src)]))['version']
        def preview(**settings):
            return ui.api('preview',dict(version=v,models=[],settings=settings))
        fixed=preview(iconFile=p.name,convertSlot='2')
        self.assertEqual(fixed['report']['channels'],['Metal 1'])
        self.assertEqual(fixed['report']['originals'][0]['slots'],[])
        a=preview(iconFile='robe.plt')
        opts=dict(iconFile='robe.plt',dyes=['#459912']*10,
                  paint=dict(signature=a['signature'],pixels={'67':2}))
        b=preview(**opts)
        source=b['report']['originals'][0]
        self.assertEqual(source['file'],'robe.plt')
        self.assertEqual(source['size'],[64,64])
        self.assertEqual([(s['name'],s['pixels'],s['kind']) for s in source['slots']],
                         [('Skin',1,'body'),('Cloth 2',1,'material'),('Leather 2',2,'material')])
        self.assertEqual(source['slots'][1]['previewHex'],'#459912')
        self.assertEqual(source['slots'][1]['palette'],'pal_cloth01.tga')
        self.assertEqual(b['report']['channels'],['Metal 1','Leather 2'])
        self.assertNotEqual(a['original'],b['original'])
        self.assertEqual(b['original'],preview(iconFile='robe.plt',dyes=opts['dyes'])['original'])
        result=run(ui.lib,[dict(models=[],settings=opts)],str(self.root))
        self.assertEqual(result['results'][0]['originals'],[source])

    def test_original_multi_and_fallback(self):
        ui=Workspace({})
        def preview():
            v=ui.api('scan',dict(paths=[str(self.src)]))['version']
            return ui.api('preview',dict(version=v,models=['pfh0_robe039','pfh0_chest077'],settings={}))
        missing=preview()
        self.assertIsNone(missing['original'])
        self.assertEqual(missing['report']['originals'],[])
        (self.src/'ipf_robe039.plt').write_bytes(b'bad plt')
        Image.new('RGBA',(64,128),'blue').save(self.src/'ipf_robe039.tga')
        (self.src/'ipf_chest077.plt').write_bytes(encode_plt(self.a))
        result=preview()
        icons=result['report']['originals']
        self.assertEqual([i['file'] for i in icons],['ipf_robe039.tga','ipf_chest077.plt'])
        self.assertEqual(len(result['otherOriginals']),1)
        self.assertEqual(icons[0]['slots'],[])
        self.assertEqual(icons[0]['size'],[64,128])
        self.assertEqual([s['slot'] for s in icons[1]['slots']],[2,3,4,6])
        self.assertTrue(any('Cannot preview' in n for n in result['report']['notes']))

    def test_paint(self):
        p=self.icon_source()
        before=p.read_bytes()
        lib=Library([str(self.src)])
        opts=dict(convertSlot='4',iconFile='item.png',format='PLT')
        scene=Scene(lib,[],opts)
        a=scene.paint().plt
        self.assertEqual(a[2,3].tolist(),[254,4])
        self.assertEqual(a[3,4,0],255)
        opts['paint']=dict(signature=scene.signature,pixels={str(3*64+3):7,'0':5})
        opts['dyes']=['#eeeeee']*10
        r=run(lib,[dict(models=[],settings=opts)],str(self.root))
        b=plt_pixels((Path(r['path'])/'001'/'item.plt').read_bytes())[::-1]
        a[3,3,1]=7
        np.testing.assert_array_equal(a,b)
        self.assertEqual(before,p.read_bytes())
        with self.assertRaisesRegex(ValueError,'Icon changed'):
            Scene(lib,[],dict(opts,convertSlot=2)).paint()
        n=['pfh0_robe012']
        np.testing.assert_array_equal(Scene(lib,n,{}).paint().plt,Scene(lib,n,dict(convertSlot=4)).paint().plt)
        self.assertIsNotNone(Scene(lib,n,dict(convertSlot=4,texture='item.png')).meshes[0].texture)

    def test_swatch_sources_and_materials(self):
        override=self.root/'custom'
        override.mkdir()
        ui=Workspace({})
        def scan(*sources):
            return ui.api('scan',dict(paths=list(map(str,sources))))['version']
        def chart(material):
            return ui.api('palette',dict(version=v,material=material))
        rows=np.zeros((3,256,4),np.uint8)
        rows[:,:,0]=np.arange(3)[:,None]
        rows[:,:,1]=np.arange(256)
        rows[:,:,3]=255
        Image.fromarray(rows).save(self.src/'pal_cloth01.tga')
        Image.fromarray(rows[:1]).save(override/'pal_cloth01.tga')
        Image.fromarray(rows[::-1]).save(self.src/'pal_leath01.tga')
        rows[0,:,3]=0
        Image.fromarray(rows).save(self.src/'pal_armor01.tga')
        v=scan(override,self.src)
        self.assertEqual(chart('Cloth')['swatches'],[['#005000','#00af00','#00dc00']])
        self.assertEqual(chart('Metal')['swatches'][0],['#96969b']*3)
        self.assertEqual(chart('Leather')['swatches'][0][1],'#02af00')
        for invalid in ('Skin','../pal_armor01.tga','',None):
            with self.assertRaisesRegex(ValueError,'Choose Metal'):
                chart(invalid)
        v=scan(self.src,override)
        self.assertEqual(chart('Cloth')['swatches'][2][1],'#02af00')
        v=scan(override)
        with self.assertRaisesRegex(ValueError,'pal_leath01.tga'):
            chart('Leather')
        Image.new('RGBA',(255,4)).save(override/'pal_leath01.tga')
        v=scan(override)
        with self.assertRaisesRegex(ValueError,'256 intensity columns'):
            chart('Leather')

    def test_colours_and_sheets(self):
        import json
        self.icon_source()
        rows=np.zeros((176,256,4),np.uint8)
        rows[:,:,0]=np.arange(176)[:,None]
        rows[:,:,1]=np.arange(256)
        rows[:,:,3]=255
        Image.fromarray(rows).save(self.src/'pal_cloth01.tga')
        ui=Workspace({})
        v=ui.api('scan',dict(paths=[str(self.src)],output=str(self.root)))['version']
        opts=dict(iconFile='item.png',convertSlot='4',colourList='0\n,,175,,,\n#239ade',nui=True)
        job=dict(models=[],settings=opts)
        r=ui.api('preview',dict(version=v,**job))
        self.assertEqual(r['problem'],'')
        self.assertEqual(len(r['samples']),3)
        chart=ui.api('palette',dict(version=v,material='Cloth'))
        self.assertEqual(len(chart['swatches']),176)
        res=ui.api('export',dict(version=v,jobs=[job],output=str(self.root)))
        self.assertEqual(res['results'][0]['colours'],3)
        d=Path(res['path'])/'001'
        layout=json.loads((d/'nui'/'layout.json').read_text())
        layer=layout['layers'][0]
        self.assertEqual(layer['count'],176)
        self.assertTrue((d/'nui'/'review.html').exists())
        atlas=np.array(Image.open(d/'nui'/(layer['resref']+'.tga')))
        for i,colour in enumerate([(0,175,0,255),(175,175,0,255),(35,154,222,255)],1):
            stem=d/'colours'/f'item_{i:03}'
            with Image.open(stem.with_suffix('.tga')) as im:
                self.assertEqual(im.getpixel((3,3)),colour)
                self.assertEqual(im.getpixel((4,3))[3],0)
                with Image.open(stem.with_suffix('.png')) as png:
                    self.assertEqual(im.tobytes(),png.tobytes())
                    if i<=2:
                        self.assertEqual(chart['swatches'][colour[0]][1],'#'+bytes(png.getpixel((3,3))[:3]).hex())
        self.assertEqual(atlas[10*64+3,15*64+3].tolist(),[175,175,0,255])
        opts['colourList']='176'
        self.assertIn('0–175',ui.api('preview',dict(version=v,**job))['problem'])
        opts['colourList']='1'
        opts['listSlot']='7'
        self.assertIn('absent',ui.api('preview',dict(version=v,**job))['problem'])

    def test_list_validation(self):
        from icon_dyes import colour_list
        self.assertEqual(colour_list('0\n#abcdef',3)[0][1],['','0','','','',''])
        for invalid in ['-1','256','1,2','coffee','#FF00GG',',,,,,','3\n'*257]:
            with self.assertRaises(ValueError):
                colour_list(invalid)

    def test_split(self):
        r=run(self.lib,[dict(models=['pfh0_robe039','pfh0_chest077'],settings=dict(split=True))],str(self.root))
        self.assertEqual(len(r['results'][0]['outputs']),3)


if __name__=='__main__':
    unittest.main()
