"""All notification/heartbeat/tile network activity is mocked, never operational."""
import copy
from datetime import timedelta
from io import BytesIO
import json
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

from PIL import Image
import pytest
import requests
from shapely.geometry import box

import aquapulse as app
import notifications as alerts
import earthquake_map
from classification import FILTER_DEFAULTS, Geography
from test_aquapulse import NOW, checkpoint, response, session, state
from test_classification import event


@pytest.fixture(autouse=True)
def fake_secrets(monkeypatch):
    for key in ('TELEGRAM_BOT_TOKEN','TELEGRAM_CHAT_ID','HEALTHCHECKS_PING_URL'):
        monkeypatch.delenv(key, raising=False)


@pytest.fixture
def config():
    config = copy.deepcopy(app.DEFAULTS)
    config['notifications']['telegram']['enabled'] = True
    config['notifications']['include_map'] = False
    return config


@pytest.fixture
def credentials(monkeypatch, config):
    for key,value in {'TELEGRAM_BOT_TOKEN':'123456:FAKE_TEST_TOKEN', 'TELEGRAM_CHAT_ID':'-123456',
                      'HEALTHCHECKS_PING_URL':'https://hc-ping.com/00000000-0000-0000-0000-000000000000'}.items():
        monkeypatch.setenv(key,value)
    return alerts.load_credentials(config)


@pytest.fixture
def db(tmp_path):
    db=app.open_database(tmp_path/'alerts.sqlite3')
    yield db
    db.close()


@pytest.fixture
def geography():
    return Geography(box(12,41,13,43),box(11.5,40.5,13.5,43.5))


def poll(db, config, geography, item=None, minute=0):
    return app.poll_once(db,config,session(response([item or event()])), NOW+timedelta(minutes=minute),geography)


def pending(db):
    return db.execute("SELECT kind,payload_json,status,attempts,next_attempt_at FROM notifications WHERE status='pending' ORDER BY id").fetchall()


def api_response(status=200, data=None):
    result=response(status=status,data={'ok':True,'result':{'message_id':1}} if data is None else data)
    result.text='OK'
    return result


def send(db,config,credentials,now=NOW,results=None):
    client=Mock()
    client.post.side_effect=results or [api_response()]*4
    alerts.deliver_pending(db,config,credentials,client,now)
    return client


@pytest.mark.parametrize('values',[
    {'notifications':None}, {'notifications':{'telegram':True}},
    {'notifications':{'telegram':{'enabled':'true'}}}, {'notifications':{'include_map':1}},
    {'notifications':{'map_width_km':float('nan')}}, {'notifications':{'map_width_km':1001}},
    {'notifications':{'retry_interval_seconds':0}}, {'notifications':{'revision_thresholds':{'magnitude':-1}}},
    {'notifications':{'revision_thresholds':{'depth_km':True}}}, {'notifications':{'other':1}},
    {'heartbeat':{'enabled':1}}, {'heartbeat':{}}, {'heartbeat':{'unknown':True}},
])
def test_invalid_config(values):
    config=copy.deepcopy(app.DEFAULTS)|values
    with pytest.raises(ValueError): alerts.validate_config(config)


def test_independent_credentials(config,monkeypatch):
    with pytest.raises(ValueError,match='TELEGRAM_BOT_TOKEN'):alerts.load_credentials(config)
    config['notifications']['telegram']['enabled']=False
    config['heartbeat']['enabled']=True
    with pytest.raises(ValueError,match='HEALTHCHECKS_PING_URL'):alerts.load_credentials(config)
    config['heartbeat']['enabled']=False
    assert alerts.load_credentials(config)=={}


@pytest.mark.parametrize('key,value', [('TELEGRAM_BOT_TOKEN','bad'),('TELEGRAM_CHAT_ID','group-name'),
    ('HEALTHCHECKS_PING_URL','http://hc-ping.com/SECRET'),('HEALTHCHECKS_PING_URL','https://hc-ping.com/00000000-0000-0000-0000-000000000000/fail')])
def test_invalid_credentials(config,credentials,monkeypatch,key,value):
    config['heartbeat']['enabled']=True
    monkeypatch.setenv(key,value)
    with pytest.raises(ValueError) as error:alerts.load_credentials(config)
    assert value not in str(error.value)


def test_disabled_no_requests(db,geography):
    config=copy.deepcopy(app.DEFAULTS)
    client=session(response([event()]))
    app.poll_once(db,config,client,NOW,geography)
    client.reset_mock()
    alerts.deliver_pending(db,config,{},client,NOW)
    alerts.heartbeat(config,{},client)
    assert client.mock_calls==[]
    assert db.execute('SELECT count(*) FROM notifications').fetchone()[0]==0


def test_new_dedup_and_atomicity(db,config,credentials,geography):
    poll(db,config,geography)
    poll(db,config,geography)
    assert len(pending(db))==1 and pending(db)[0][0]=='new'
    client=send(db,config,credentials)
    assert client.post.call_count==1
    poll(db,config,geography,minute=1)
    send(db,config,credentials)
    assert not pending(db)
    assert db.execute("SELECT count(*) FROM notifications WHERE status='delivered'").fetchone()[0]==1


def test_eligibility_revision_and_stale_pending(db,config,credentials,geography):
    poll(db,config,geography,event(mag=3))
    assert not pending(db)
    poll(db,config,geography,event(mag=4),1)
    assert pending(db)[0][0]=='new'
    poll(db,config,geography,event(mag=4.4),2)
    payload=json.loads(pending(db)[0][1])
    assert payload['solution']['feature']['properties']['mag']==4.4
    poll(db,config,geography,event(mag=3),3)
    assert not pending(db)  # never send an obsolete candidate or unknown withdrawal
    assert send(db,config,credentials,NOW+timedelta(minutes=5)).post.call_count==0


@pytest.mark.parametrize('changes', [
    {'mag':4.3}, {'depth':15}, {'lon':12.9},
])
def test_significant_updates(db,config,credentials,geography,changes):
    poll(db,config,geography)
    send(db,config,credentials)
    poll(db,config,geography,event(**changes),1)
    assert pending(db)[0][0]=='update'
    assert json.loads(pending(db)[0][1])['changes']


def test_accumulated_revisions_compared_with_delivered(db,config,credentials,geography):
    poll(db,config,geography)
    send(db,config,credentials)
    poll(db,config,geography,event(mag=4.1),1)
    poll(db,config,geography,event(mag=4.2),2)
    assert not pending(db)
    poll(db,config,geography,event(mag=4.3),3)
    assert pending(db)[0][0]=='update'
    assert json.loads(pending(db)[0][1])['previous']['feature']['properties']['mag']==4


def test_magnitude_scale_and_withdrawal_renewal(db,config,credentials,geography):
    poll(db,config,geography)
    send(db,config,credentials)
    item=event();item['properties']['magType']='Mwp'
    poll(db,config,geography,item,1)
    assert 'scales not converted' in pending(db)[0][1]
    send(db,config,credentials,NOW+timedelta(minutes=1))
    poll(db,config,geography,event(mag=3),2)
    assert pending(db)[0][0]=='withdrawn'
    assert 'magnitude outside' in pending(db)[0][1]
    send(db,config,credentials,NOW+timedelta(minutes=2))
    poll(db,config,geography,event(),3)
    assert pending(db)[0][0]=='new' and json.loads(pending(db)[0][1])['renewed']


def test_pending_withdrawal_superseded_by_renewal(db,config,credentials,geography):
    poll(db,config,geography);send(db,config,credentials)
    poll(db,config,geography,event(mag=3),1)
    poll(db,config,geography,event(),2)
    assert not pending(db)  # team never received the superseded withdrawal


def test_config_restart_no_retrospective_flood(db,config,geography):
    poll(db,config,geography,event(mag=3))
    config['filters']=FILTER_DEFAULTS|{'min_magnitude':2}
    app.reclassify(db,config,geography,'{"policy":"lowered"}')
    alerts.reconcile_pending(db)
    assert not pending(db)
    poll(db,config,geography,event(mag=3),1)
    assert not pending(db)


def test_config_restart_cancels_unsent_candidate(db,config,geography):
    poll(db,config,geography)
    config['filters']=FILTER_DEFAULTS|{'min_magnitude':5}
    app.reclassify(db,config,geography,'{"policy":"raised"}')
    alerts.reconcile_pending(db)
    assert not pending(db)


def test_format_timezone_coordinates_and_missing_metadata(db,config,geography):
    item=event();item['properties'].pop('place');item['properties'].pop('magType')
    config['filters']=FILTER_DEFAULTS|{'min_magnitude':None}
    item['properties'].pop('mag')
    poll(db,config,geography,item)
    payload=json.loads(pending(db)[0][1])
    text,buttons=alerts.format_message('new',payload)
    assert 'CET' in text and 'UTC: 28 Nov 2026, 20:00:00' in text
    assert 'unavailable' in text.lower()
    payload['solution']['feature']['properties']['time']='2026-07-01T12:00:00'
    assert '14:00:00 CEST' in alerts.format_message('update',payload)[0]
    urls=[b['url'] for b in buttons['inline_keyboard'][0]]
    assert urls[0]=='https://terremoti.ingv.it/event/1'
    assert parse_qs(urlsplit(urls[1]).query)['query']==['42,12.8']
    assert parse_qs(urlsplit(urls[2]).query)['destination']==['42,12.8']


def test_pending_survives_restart_retry_and_rate_limit(tmp_path,config,credentials,geography):
    path=tmp_path/'retry.sqlite3'
    db=app.open_database(path);poll(db,config,geography)
    client=send(db,config,credentials,results=[api_response(429,{'ok':False,'parameters':{'retry_after':600}})])
    assert pending(db)[0][3]==1
    db.close();db=app.open_database(path)
    assert send(db,config,credentials,NOW+timedelta(seconds=300)).post.call_count==0
    assert send(db,config,credentials,NOW+timedelta(seconds=600)).post.call_count==1
    assert not pending(db)
    db.close()


@pytest.mark.parametrize('result',[requests.Timeout('SECRET_URL'),requests.ConnectionError('SECRET_URL'),
    api_response(403,{'ok':False,'description':'SECRET_TOKEN'}),api_response(200,{'ok':False,'error_code':400}),
    api_response(500,{}), api_response(200,[])])
def test_telegram_errors_are_retryable_and_sanitized(db,config,credentials,geography,result,caplog):
    poll(db,config,geography)
    send(db,config,credentials,results=[result])
    assert pending(db)[0][3]==1
    assert 'SECRET_' not in caplog.text
    assert 'SECRET_' not in db.execute('SELECT last_error FROM notifications').fetchone()[0]
    assert checkpoint(db)[0]==NOW.isoformat()


def test_invalid_telegram_json(db,config,credentials,geography):
    poll(db,config,geography)
    invalid=api_response();invalid.json.side_effect=ValueError('response body SECRET')
    send(db,config,credentials,results=[invalid])
    assert pending(db) and 'invalid JSON' in db.execute('SELECT last_error FROM notifications').fetchone()[0]


def test_map_failure_and_photo_fallback(db,config,credentials,geography,monkeypatch):
    poll(db,config,geography)
    config['notifications']['include_map']=True
    monkeypatch.setattr(alerts,'regional_map',Mock(side_effect=requests.Timeout('SECRET_TILE')))
    client=send(db,config,credentials)
    assert client.post.call_count==1
    assert client.post.call_args.kwargs['files'] is None
    # Renew a separate candidate, map works but photo is rejected; text still sent.
    item=event();item['properties']['eventId']=2
    poll(db,config,geography,item)
    monkeypatch.setattr(alerts,'regional_map',Mock(return_value=b'fake_png'))
    client=send(db,config,credentials,results=[api_response(400,{'ok':False}),api_response()])
    assert client.post.call_count==2
    assert client.post.call_args_list[0].kwargs['files']['photo'][1]==b'fake_png'
    assert client.post.call_args_list[1].kwargs['files'] is None
    assert not pending(db)


def test_photo_rate_limit_defers_text_fallback(db,config,credentials,geography,monkeypatch):
    poll(db,config,geography);config['notifications']['include_map']=True
    monkeypatch.setattr(alerts,'regional_map',Mock(return_value=b'fake_png'))
    client=send(db,config,credentials,results=[api_response(429,{'ok':False,'parameters':{'retry_after':600}})])
    assert client.post.call_count==1
    assert json.loads(pending(db)[0][1])['text_only']
    client=send(db,config,credentials,NOW+timedelta(minutes=10))
    assert client.post.call_args.kwargs['files'] is None


def test_mocked_map_tiles_and_budget():
    image=BytesIO();Image.new('RGB',(256,256),'#cbdabb').save(image,format='PNG')
    client=Mock()
    def tile(*args,**kwargs):
        result=api_response();result.iter_content.return_value=[image.getvalue()];return result
    client.get.side_effect=tile
    result=earthquake_map.regional_map(12.8,42,100,client)
    output=Image.open(BytesIO(result))
    assert output.size==(640,480)
    assert 1 <= client.get.call_count <= 9
    assert output.getpixel((320,240)) != (203,218,187)
    assert all(c.kwargs['headers']['User-Agent']==earthquake_map.USER_AGENT for c in client.get.call_args_list)
    client.get.side_effect=lambda *a,**k: api_response(404)
    with pytest.raises(ValueError):earthquake_map.regional_map(12.8,42,100,client)


def test_invalid_tile_response():
    client=Mock();result=api_response();result.iter_content.return_value=[b'not an image'];client.get.return_value=result
    with pytest.raises(OSError):earthquake_map.regional_map(12.8,42,100,client)


def test_failure_recovery_episode_dedup_across_restart(tmp_path,config,credentials,geography):
    path=tmp_path/'health.sqlite3'
    db=app.open_database(path)
    poll(db,config,geography,event(mag=3))
    for minute in range(1,5):
        with pytest.raises(requests.Timeout):
            app.poll_once(db,config,session(requests.Timeout('secret')),NOW+timedelta(minutes=minute),geography)
    assert len(pending(db))==1 and pending(db)[0][0]=='failure'
    send(db,config,credentials,NOW+timedelta(minutes=4))
    db.close();db=app.open_database(path)
    with pytest.raises(requests.Timeout):
        app.poll_once(db,config,session(requests.Timeout('secret')),NOW+timedelta(minutes=5),geography)
    assert not pending(db)
    app.poll_once(db,config,session(response(status=204)),NOW+timedelta(minutes=6),geography)
    assert len(pending(db))==1 and pending(db)[0][0]=='recovered'
    assert json.loads(pending(db)[0][1])['duration_s']==360
    app.poll_once(db,config,session(response(status=204)),NOW+timedelta(minutes=7),geography)
    assert len(pending(db))==1
    db.close()


def test_recovery_cancels_unreported_failure(db,config,geography):
    for minute in range(3):
        with pytest.raises(requests.Timeout):
            app.poll_once(db,config,session(requests.Timeout()),NOW+timedelta(minutes=minute),geography)
    assert pending(db)
    app.poll_once(db,config,session(response(status=204)),NOW+timedelta(minutes=4),geography)
    assert not pending(db)


@pytest.mark.parametrize('empty',[True,False])
def test_heartbeat_only_after_committed_success(db,config,credentials,geography,empty):
    config['heartbeat']['enabled']=True
    credentials['HEALTHCHECKS_PING_URL']='https://hc-ping.com/00000000-0000-0000-0000-000000000000'
    client=session(response(status=204) if empty else response([event()]))
    def get(*args,**kwargs):
        if 'params' in kwargs:
            return response(status=204) if empty else response([event()])
        assert not db.in_transaction
        assert checkpoint(db)[0]==NOW.isoformat()
        return api_response()
    client.get.side_effect=get
    app.poll_once(db,config,client,NOW,geography,credentials)
    assert client.get.call_count==2


@pytest.mark.parametrize('rollback',[False,True])
def test_no_heartbeat_after_failed_acquisition(db,config,credentials,geography,rollback):
    config['heartbeat']['enabled']=True
    if rollback:
        db.execute("CREATE TRIGGER fail BEFORE INSERT ON revisions BEGIN SELECT RAISE(ABORT,'failure'); END")
    client=session(response([event()]) if rollback else requests.Timeout('secret'))
    with pytest.raises((requests.RequestException,app.sqlite3.Error)):
        app.poll_once(db,config,client,NOW,geography,credentials)
    assert client.get.call_count==1
    assert not checkpoint(db)
    assert not db.execute('SELECT count(*) FROM notifications').fetchone()[0]


def test_heartbeat_failure_redacted_and_nonfatal(db,config,credentials,geography,caplog):
    config['heartbeat']['enabled']=True
    credentials['HEALTHCHECKS_PING_URL']='https://hc-ping.com/00000000-0000-0000-0000-000000000000'
    client=session(response(status=204),requests.Timeout(credentials['HEALTHCHECKS_PING_URL']))
    app.poll_once(db,config,client,NOW,geography,credentials)
    assert checkpoint(db)
    assert 'Heartbeat transmission failed' in caplog.text and credentials['HEALTHCHECKS_PING_URL'] not in caplog.text


def test_secret_redaction_in_health_logs(db,config,credentials,geography,monkeypatch,caplog):
    secret='SECRET_VALUE';monkeypatch.setenv('TELEGRAM_BOT_TOKEN',secret)
    with pytest.raises(ValueError):
        app.poll_once(db,config,session(ValueError('bad https://example.com/'+secret)),NOW,geography)
    assert secret not in caplog.text
    assert secret not in state(db)['most_recent_error']


def test_delivery_bounded_work_and_outside_transaction(db,config,credentials,geography):
    for identity in range(1,5):
        item=event();item['properties']['eventId']=identity
        poll(db,config,geography,item)
    client=Mock()
    def post(*args,**kwargs):
        assert not db.in_transaction
        return api_response()
    client.post.side_effect=post
    alerts.deliver_pending(db,config,credentials,client,NOW)
    assert client.post.call_count==2
    assert len(pending(db))==2


def test_notification_creation_rolls_back_with_checkpoint(db,config,geography):
    db.execute("CREATE TRIGGER fail BEFORE INSERT ON state WHEN NEW.key='checkpoint' BEGIN SELECT RAISE(ABORT,'rollback'); END")
    with pytest.raises(app.sqlite3.Error):poll(db,config,geography)
    assert not pending(db)
    assert db.execute('SELECT count(*) FROM events').fetchone()[0]==0
    assert not checkpoint(db)


def test_caption_budget_avoids_tile_requests(db,config,credentials,geography,monkeypatch):
    poll(db,config,geography)
    raw=json.loads(pending(db)[0][1]);raw['changes']=['Large update ' * 500]
    db.execute('UPDATE notifications SET payload_json=?',(json.dumps(raw),));db.commit()
    config['notifications']['include_map']=True
    mocked=Mock();monkeypatch.setattr(alerts,'regional_map',mocked)
    client=send(db,config,credentials)
    assert not mocked.called
    assert len(client.post.call_args.kwargs['data']['text'].encode('utf-16-le'))//2<=4096


def test_failure_during_delivery_does_not_roll_back_acquisition(db,config,credentials,geography):
    client=session(response([event()]))
    app.poll_once(db,config,client,NOW,geography,credentials)
    db.execute("CREATE TRIGGER fail BEFORE UPDATE ON notifications BEGIN SELECT RAISE(ABORT,'queue unavailable'); END")
    with pytest.raises(app.sqlite3.Error):send(db,config,credentials)
    assert checkpoint(db)[0]==NOW.isoformat()
    assert db.execute('SELECT count(*) FROM events').fetchone()[0]==1


def test_map_and_telegram_follow_heartbeat_in_main(tmp_path,monkeypatch,credentials):
    path=tmp_path/'config.yaml'
    path.write_text('''database: test.sqlite3
notifications:
  telegram:
    enabled: true
  include_map: true
heartbeat:
  enabled: true
''')
    client=Mock()
    client.headers={};client.__enter__=Mock(return_value=client);client.__exit__=Mock(return_value=False)
    calls=[]
    item=event();item['properties']['time']=app.utcnow().isoformat()
    def get(url,**kwargs):
        if 'params' in kwargs:
            calls.append('acquisition');return response([item])
        calls.append('heartbeat');return api_response()
    def photo(*args,**kwargs):calls.append('map');return b'fake'
    def post(*args,**kwargs):calls.append('telegram');return api_response()
    client.get.side_effect=get;client.post.side_effect=post
    monkeypatch.setattr(app.requests,'Session',lambda:client)
    monkeypatch.setattr(alerts,'regional_map',photo)
    # A fixed poll clock ensures the synthetic event occurs at the monitoring boundary.
    monkeypatch.setattr(app,'utcnow',lambda:alerts.utc(item['properties']['time']))
    monkeypatch.setattr('sys.argv',['aquapulse.py','--config',str(path),'--once'])
    assert app.main()==0
    assert calls==['acquisition','heartbeat','map','telegram']


def test_mocked_map_budget_timeout():
    with pytest.raises(ValueError):
        earthquake_map.regional_map(12,42,100,Mock(),deadline=-1)


def test_alert_snapshots_and_policies_migrate_unchanged(tmp_path,config,credentials,geography):
    path=tmp_path/'old.sqlite3'
    db=app.open_database(path)
    app.reclassify(db,config,geography,'{"software":"0.3-test"}')
    poll(db,config,geography)
    send(db,config,credentials,results=[requests.Timeout('failed')])
    originals={t:db.execute(f'SELECT * FROM {t} ORDER BY 1').fetchall() for t in ('events','revisions','state','notifications')}
    db.close();db=app.open_database(path)
    assert all(db.execute(f'SELECT * FROM {t} ORDER BY 1').fetchall()==rows for t,rows in originals.items())
    assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    assert db.execute('PRAGMA foreign_key_check').fetchall()==[]
    db.close()


@pytest.mark.parametrize('invalid_json',[False,True])
def test_rate_limit_header_blocks_photo_fallback(db,config,credentials,geography,monkeypatch,invalid_json):
    poll(db,config,geography);config['notifications']['include_map']=True
    monkeypatch.setattr(alerts,'regional_map',Mock(return_value=b'fake_png'))
    result=api_response(429,{'ok':False});result.headers={'Retry-After':'900'}
    if invalid_json:
        result.json.side_effect=ValueError('not JSON')
    client=send(db,config,credentials,results=[result])
    assert client.post.call_count==1
    assert alerts.utc(state(db)['telegram_retry_after'])==NOW+timedelta(seconds=900)
