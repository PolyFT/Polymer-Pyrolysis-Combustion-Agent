"""Opt-in DeepSeek action selection. Transmit only bounded integer counters."""
import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener, HTTPRedirectHandler
from orchestrator.followup import allowed_choices

URL = 'https://api.deepseek.com/chat/completions'
MODEL = 'deepseek-flash'
FIELDS = ('unmatched_peaks', 'possible_gc_coelution', 'new_compatible_references',
          'remaining_tool_calls', 'completed_gc_reviews')


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def choose(facts):
    counts = {k: facts[k] for k in FIELDS if k in facts}
    if (not set(FIELDS[:3]).issubset(counts) or
            any(type(n) is not int or not 0 <= n <= 100000000 for n in counts.values())):
        raise ValueError('Invalid decision counters')
    allowed = allowed_choices(counts)
    if len(allowed) == 1:
        return 'C'
    token = os.environ.get('DEEPSEEK_API_KEY', '').strip()
    if not token:
        raise ValueError('DEEPSEEK_API_KEY is required for the selected policy')
    spec = {'A':'search compatible expanded reference library',
            'B':'inspect GC ion maxima for suspected coelution',
            'C':'stop and retain unresolved signals'}
    prompt = {'observations':counts, 'choices':{k:spec[k] for k in allowed}}
    body = dict(model=MODEL, thinking={'type':'disabled'}, max_tokens=48,
                response_format={'type':'json_object'}, messages=[
        {'role':'system','content':'Select one permitted next analytical action from the evidence. Return JSON only, with a single action letter, e.g. {"action":"C"}. Never assign identities.'},
        {'role':'user','content':json.dumps(prompt)}])
    req = Request(URL, data=json.dumps(body).encode(),
                  headers={'Content-Type':'application/json','Authorization':'Bearer '+token})
    try:
        with build_opener(NoRedirect()).open(req,timeout=25) as resp:
            raw=resp.read(65537)
        if len(raw)>65536:
            raise ValueError
        msg=json.loads(raw)['choices'][0]['message']
        choice=json.loads(msg['content'])
    except HTTPError as exc:
        raise RuntimeError('DeepSeek HTTP '+str(exc.code)) from None
    except (OSError, URLError):
        raise RuntimeError('DeepSeek transport unavailable') from None
    except (ValueError, KeyError, IndexError, TypeError):
        raise RuntimeError('Invalid DeepSeek response') from None
    if not isinstance(choice,dict) or set(choice)!={'action'} or choice['action'] not in allowed:
        return 'invalid'
    return choice['action']
