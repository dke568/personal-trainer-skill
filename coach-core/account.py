"""Training-only intake, one athlete per independent private repository."""
import re
from common import decode, digest, encode, path, read, require, transact
from coach_tools import iso_day
from diary_backup import ALLOWED, validate_state
from training_modes import guidance
import fork_diary
import start_diary

CONFIG='coach-config/personal.json'
FIELDS={'language','tone','detail','units','timezone','days','equipment',
        'experience','goals','constraints','preferences','nickname','mode','priority',
        'success_measure','recent_training','recovery','minutes'}
LISTS={'days','equipment','goals','constraints','preferences'}


def validate_options(data):
    require(isinstance(data,dict) and set(data)<=FIELDS, 'unsupported setting')
    for key,v in data.items():
        if key in LISTS:
            require(isinstance(v,list) and len(v)<=40 and
                    all(isinstance(s,str) and 0<len(s.strip())<=350 for s in v), 'invalid '+key)
        elif key=='minutes':
            require(type(v) is int and 1<=v<=1440,'invalid duration')
        else:
            require(isinstance(v,str) and 0<len(v.strip())<=1200, 'invalid '+key)
    require(data.get('units','kg') in ('kg','lb'), 'use kg or lb')
    require(re.fullmatch(r'[A-Za-z]{2,3}(?:-[A-Za-z]{2,8})*|auto',data.get('language','auto')),
            'use a language tag or auto')
    if 'mode' in data or 'priority' in data:
        guidance(data.get('mode'),data.get('priority'))
    return data


def private(meta):
    require(meta.get('visibility')=='private' and meta.get('fork') is False
            and meta.get('push') is True and meta.get('authorized') is True, 'private owner access required')
    repo=meta['repository_full_name']
    require(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+',repo)
            and repo.split('/')[1] not in {'.','..'}
            and meta['login'].lower()==repo.split('/')[0].lower(), 'wrong owner')
    require(fork_diary.valid_sha(meta['head']) and fork_diary.valid_sha(meta['tree']),
            'missing head or tree')
    require(re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_./-]*',meta['branch']) and
            '..' not in meta['branch'] and '//' not in meta['branch'], 'invalid branch')
    iso_day(meta['recorded_at'], 'recorded_at')
    return repo


def binding(meta, athlete, opts):
    private(meta)
    require(re.fullmatch(r'[a-z0-9][a-z0-9_-]*',athlete), 'bad athlete')
    return {'schema_version':1,'athlete_id':athlete,'options':validate_options(opts),
            'repository':meta['repository_full_name'],'branch':meta['branch'],
            'scope':'training_only','updated_at':meta['recorded_at']}


def personal(root, validate=False):
    data={}
    for folder in ('coach-data','coach-config'):
        d=path(root,folder)
        if not d.exists():
            continue
        require(d.is_dir(),'storage path is not a directory')
        for f in d.rglob('*'):
            name=f.relative_to(root).as_posix()
            path(root,name)
            if f.is_file() and name not in {'coach-config/example.json','coach-config/README.md',
                                            'coach-data/INDEX.md'}:
                data[name]=read(root,name)
    if validate:
        verify_data(data)
    return data


def verify_data(data):
    if CONFIG in data:
        doc=decode(data[CONFIG])
        require(doc['schema_version']==1 and doc['scope']=='training_only','configuration needs migration')
        validate_options(doc['options'])
        require(re.fullmatch(r'[a-z0-9][a-z0-9_-]*',doc['athlete_id']), 'invalid athlete')
        require('coach-data/'+doc['athlete_id']+'/storage.json' in data, 'profile missing')
    ids={n.split('/')[1] for n in data if n.startswith('coach-data/') and n.endswith('/storage.json')}
    require(len(ids)<=1,'multiple athletes found')
    for uid in ids:
        prefix='coach-data/'+uid+'/'
        files={k:data[prefix+k].decode('utf-8') for k in ALLOWED if prefix+k in data}
        cfg=validate_state(files)
        require(cfg['athlete_id']==uid, 'wrong data directory')
        if CONFIG in data:
            mode=decode(files['profile.json']).get('training_mode',{})
            if 'mode' in doc['options']:
                require(all(doc['options'].get(k)==mode.get(k) for k in ('mode','priority')),
                        'settings and profile disagree')
        if CONFIG in data:
            require(cfg['repository_full_name']==doc['repository'] and
                    cfg['branch']==doc['branch'], 'storage binding mismatch')


def options_profile(profile,options,date):
    if 'mode' in options:
        profile['training_mode']={'mode':options['mode'],'source':'user_report',
                                  'status':'confirmed','selected_at':date}
        if 'priority' in options:
            profile['training_mode']['priority']=options['priority']
    return profile


def onboarding(meta, answers):
    private(meta)
    choices=validate_options(answers)
    bundle=start_diary.initial_bundle(meta,options_profile({},choices,meta['recorded_at']))
    result={f['path']:f['content'].encode() for f in bundle['files']}
    result[CONFIG]=encode(binding(meta,'me',choices))
    verify_data(result)
    return result


def import_diary(meta,files,answers,source_head):
    """Preserve historical records byte for byte. Append one administrative change."""
    repo=private(meta)
    require(fork_diary.valid_sha(source_head),'missing source head')
    cfg=validate_state(files)
    require(cfg['repository_full_name'].split('/')[0].lower()==meta['login'].lower(),
            'source must belong to this user')
    require(cfg['repository_full_name'].casefold()!=repo.casefold(),'choose an independent destination')
    uid=cfg['athlete_id']
    require('priority' not in answers and 'mode' not in answers, 'migrate without changing goals')
    mode=decode(files['profile.json']).get('training_mode',{})
    target=binding(meta,uid,{**answers,**{k:mode[k] for k in ('mode','priority') if k in mode}})
    prefix='coach-data/'+uid+'/'
    old=decode(files['checkpoint.json'])
    require(meta['recorded_at']>=old['updated_at'], 'earlier than current diary')
    change={'schema_version':1,'id':'storage-migration-'+source_head[:12]+'-'+meta['head'][:12],
            'kind':'context_update','status':'confirmed','recorded_at':meta['recorded_at'],
            'athlete_id':uid,'publication_scope':'training_only',
            'source':{'kind':'user_report','note':'Owner requested a separate private copy. Source '+source_head},
            'summary':'Перенос дневника в приватное хранилище '+repo+'. Последняя запись от '+
                      old['updated_at']+'. '+old['summary'],
            'reason':'Сохранить спортивный журнал отдельно от общих методик.',
            'next_step':old['next_step']}
    base={'schema_version':1,'head':meta['head'],'tree':meta['tree'],'config':cfg,
          'files':{prefix+k:v for k,v in files.items()}}
    bundle=fork_diary.prepare(base,change)
    result={**base['files'], **{v['path']:v['content'] for v in bundle['files']}}
    storage=prefix+'storage.json'
    result[storage]=encode({'provider':'github','repository_full_name':repo,'branch':meta['branch'],
                            'athlete_id':uid,'entrypoint':prefix+'CURRENT.md'}).decode()
    ledger=prefix+'changes.jsonl'
    entry=decode(result[ledger].splitlines()[-1])
    entry.pop('entry_hash')
    for key in ('updated_files','state_hashes'):
        entry[key][storage]=fork_diary.sha256(result[storage])
    entry['entry_hash']=fork_diary.sha256(fork_diary.canonical(entry))
    result[ledger]=fork_diary.append_lines(files['changes.jsonl'],[entry])
    require(result[ledger].startswith(files['changes.jsonl']),'old history changed')
    result={k:v.encode() for k,v in result.items()}
    result[CONFIG]=encode(target)
    verify_data(result)
    return result


def apply_change(root,meta,change=None,preferences=None):
    private(meta)
    before=personal(root,True)
    if CONFIG in before:
        options=decode(before[CONFIG])
    else:
        prefix_list=[n[:-len('storage.json')] for n in before if n.endswith('/storage.json')]
        require(len(prefix_list)==1 and preferences is not None, 'use init or configure first')
        prefix=prefix_list[0]
        profile=decode(before[prefix+'profile.json'])
        initial=profile.get('training_mode',{})
        options=binding(meta,profile['athlete_id'],{k:initial[k] for k in ('mode','priority') if k in initial})
        before[CONFIG]=None
    uid=options['athlete_id']
    prefix='coach-data/'+uid+'/'
    cfg=decode(before[prefix+'storage.json'])
    require(cfg['repository_full_name']==meta['repository_full_name'] and
            cfg['branch']==meta['branch'],'wrong destination')
    base={'schema_version':1, 'config':cfg, 'head':meta['head'], 'tree':meta['tree'],
          'files':{n:b.decode() for n,b in before.items() if n.startswith(prefix) and n[len(prefix):] in ALLOWED}}
    opts=dict(options['options'])
    if preferences is not None:
        require(change is None and isinstance(preferences,dict) and preferences,'supply one preferences patch')
        if 'mode' in preferences:
            opts.pop('priority',None)
        elif 'priority' in preferences:
            require(opts.get('mode')=='hybrid','priority requires a hybrid selection')
        for k,v in preferences.items():
            require(k in FIELDS and not (k in ('mode','priority') and v is None),'invalid preferences')
            if v is None:
                opts.pop(k,None)
            else:
                opts[k]=v
        validate_options(opts)
        if before[CONFIG] and opts==options['options']:
            return {'status':'settings_unchanged'}
        change={'id':'settings-'+meta['head'][:10]+'-'+fork_diary.sha256(fork_diary.canonical(opts))[:12],
                'kind':'preference_update','status':'confirmed',
                'source':{'kind':'user_report','note':'Explicit athlete preference.'},
                'summary':'Обновлены настройки: '+', '.join(sorted(preferences)),
                'reason':'Атлет подтвердил изменение настроек.',
                'next_step':'Применить к следующему ответу. Сохранить историю и согласованный план.'}
        if {'priority','mode'} & preferences.keys():
            prior=before[prefix+'profile.json']
            profile=options_profile(decode(prior),opts,meta['recorded_at'])
            change['updates']={'profile.json':{'before_sha256':digest(prior),'content':encode(profile).decode()}}
    require(isinstance(change,dict),'missing change')
    forced={'schema_version':1,'athlete_id':uid,'publication_scope':'training_only',
            'recorded_at':meta['recorded_at']}
    require(all(change.get(k,v)==v for k,v in forced.items()), 'inconsistent change')
    if preferences is None and 'profile.json' in change.get('updates',{}):
        prior=decode(before[prefix+'profile.json'])
        new=decode(change['updates']['profile.json']['content'])
        require(prior.get('training_mode')==new.get('training_mode'), 'use preferences for mode changes')
    bundle=fork_diary.prepare(base,{**change,**forced})
    if not bundle['files']:
        return {'status':bundle['status']}
    writes={v['path']:v['content'].encode() for v in bundle['files']}
    if preferences is not None:
        writes[CONFIG]=encode(binding(meta,uid,opts))
    verify_data({**before,**writes})
    receipt=transact(root,before,writes,'before-diary')
    return {'status':'saved_locally','head':meta['head'],'backup':receipt,'paths':sorted(writes)}
