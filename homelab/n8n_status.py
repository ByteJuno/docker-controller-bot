"""Forward authenticated Telegram /status and /relay commands to the Osaka Lab status API."""
import json,time,threading,urllib.request,logging
from homelab import paths as homelab_paths


def _reply_kwargs(message):
    kwargs={}
    if getattr(message.chat,'is_forum',False):kwargs['message_thread_id']=message.message_thread_id
    return kwargs


def _relay_cmd(text):
    parts=(text or '').split(None,1)
    arg=parts[1].strip().lower() if len(parts)>1 else ''
    return 'relay_fp' if arg in ('fp','fingerprint','验真') else 'relay'


def _post_status_api(payload,timeout):
    cfg=json.loads(homelab_paths.data_file('n8n-status.json').read_text())
    req=urllib.request.Request(
        cfg['url'],
        data=json.dumps(payload).encode('utf-8'),
        headers={'X-HomeLab-Key':cfg['token'],'Content-Type':'application/json'},
    )
    with urllib.request.urlopen(req,timeout=timeout) as f:report=json.load(f)
    text=report.get('text')
    if not isinstance(text,str) or not text or len(text)>4000:raise ValueError('Invalid report')
    return text


def install(bot,menu):
    lock=threading.Lock();last={};busy=set()
    relay_lock=threading.Lock();relay_last={};relay_busy=set()

    @bot.message_handler(commands=['status'])
    def status(message):
        uid=message.from_user.id
        if not menu.allowed(message,uid):return
        with lock:
            if uid in busy or time.monotonic()-last.get(uid,0)<20:
                menu.send(message,'正在获取或刚刚获取过状态，请稍后再试。');return
            busy.add(uid);last[uid]=time.monotonic()
        try:
            text=_post_status_api({},timeout=95)
            bot.send_message(message.chat.id,text,**_reply_kwargs(message))
        except Exception as ex:
            logging.warning('n8n status query failed: %s',type(ex).__name__)
            menu.send(message,'⚠️ 暂时无法获取 Home Lab 状态，请稍后重试。')
        finally:
            with lock:busy.discard(uid)

    @bot.message_handler(commands=['relay'])
    def relay(message):
        uid=message.from_user.id
        if not menu.allowed(message,uid):return
        with relay_lock:
            if uid in relay_busy or time.monotonic()-relay_last.get(uid,0)<10:
                menu.send(message,'正在检测或刚刚检测过公益站表现，请稍后再试。');return
            relay_busy.add(uid);relay_last[uid]=time.monotonic()
        cmd=_relay_cmd(getattr(message,'text',None))
        is_fp=cmd=='relay_fp'
        wait_text='⏳ 正在执行公益站深度指纹验真（约 15~30 秒）...' if is_fp else '⏳ 正在实时检测各公益站与模型通道...'
        kwargs=_reply_kwargs(message)
        pending=None
        try:
            pending=bot.send_message(message.chat.id,wait_text,**kwargs)
        except Exception:
            pending=None
        try:
            text=_post_status_api({'cmd':cmd},timeout=125 if is_fp else 75)
            if pending is not None:
                try:
                    bot.edit_message_text(text,message.chat.id,pending.message_id)
                    return
                except Exception:
                    pass
            bot.send_message(message.chat.id,text,**kwargs)
        except Exception as ex:
            logging.warning('relay query failed: %s',type(ex).__name__)
            err='⚠️ 暂时无法获取公益站实时表现，请稍后重试。'
            if pending is not None:
                try:
                    bot.edit_message_text(err,message.chat.id,pending.message_id)
                    return
                except Exception:
                    pass
            menu.send(message,err)
        finally:
            with relay_lock:relay_busy.discard(uid)

    return status
