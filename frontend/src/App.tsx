import { useEffect, useRef, useState } from 'react';
import { LocalVideoTrack, Participant, RemoteAudioTrack, Room, RoomEvent, Track } from 'livekit-client';
import { api } from './api';
import { AgentState, ConfigInfo, SessionInfo, TranscriptMessage } from './types';

function uid() { return Math.random().toString(36).slice(2); }

type AgentEvent = {
  type: string;
  conversation_id?: string;
  response_id?: string;
  sequence_number?: number;
  text_delta?: string;
  is_final?: boolean;
  timestamp?: number;
  text?: string;
  role?: 'user' | 'assistant' | 'system';
  is_partial?: boolean;
  utterance_id?: string;
  language?: string | null;
  stt_language?: string | null;
  retrying?: boolean;
  status_code?: number;
  retry_after_s?: number;
};

export default function App() {
  const [config, setConfig] = useState<ConfigInfo | null>(null);
  const [session, setSession] = useState<SessionInfo | null>(null);
  const [status, setStatus] = useState<AgentState>('idle');
  const [error, setError] = useState<string>('');
  const [transcript, setTranscript] = useState<TranscriptMessage[]>([]);
  const [proactive, setProactive] = useState(true);
  const [connected, setConnected] = useState(false);
  const [micEnabled, setMicEnabled] = useState(false);
  const [screenSharing, setScreenSharing] = useState(false);
  const [screenStatus, setScreenStatus] = useState<'idle' | 'starting' | 'active' | 'stopping' | 'error'>('idle');

  const roomRef = useRef<Room | null>(null);
  const audioRef = useRef<HTMLDivElement | null>(null);
  const screenTrackRef = useRef<MediaStreamTrack | null>(null);
  const screenLocalTrackRef = useRef<LocalVideoTrack | null>(null);
  const seenEventKeys = useRef<Set<string>>(new Set());
  const activeUserUtterance = useRef<string | null>(null);
  const assistantStreams = useRef<Map<string, string>>(new Map());
  const committedUserUtterances = useRef<Set<string>>(new Set());
  const liveUserTextRef = useRef<{text:string; ts:number} | null>(null);

  useEffect(() => { api.config().then(c => { setConfig(c); setProactive(c.proactive_mode); }).catch(e => setError(String(e))); }, []);

  const appendSystem = (text: string) => {
    setTranscript(prev => [...prev, { id: uid(), role: 'system', text, ts: Date.now(), final: true }]);
  };

  const dedupe = (key: string) => {
    if (seenEventKeys.current.has(key)) return true;
    seenEventKeys.current.add(key);
    if (seenEventKeys.current.size > 3000) {
      const arr = Array.from(seenEventKeys.current).slice(-1500);
      seenEventKeys.current = new Set(arr);
    }
    return false;
  };

  const upsertUserTranscript = (utteranceId: string, text: string, isFinal: boolean, language?: string | null) => {
    const t = text.trim();
    if (!t) return;
    const now = Date.now();
    const norm = t.replace(/\s+/g, ' ').toLowerCase();

    if (isFinal) {
      const last = liveUserTextRef.current;
      if (last && last.text === norm && (now - last.ts) < 15000) return;
    }

    const key = `user:${utteranceId}:${isFinal ? 'final' : 'partial'}:${norm}`;
    if (dedupe(key)) return;
    if (isFinal && committedUserUtterances.current.has(utteranceId)) return;

    setTranscript(prev => {
      const msgId = `user-${utteranceId}`;
      let next = [...prev];

      // Remove any stale non-final user bubbles; only one live caption should exist.
      if (!isFinal) {
        next = next.filter(m => !(m.role === 'user' && !m.final && m.id !== msgId));
      }

      const idx = next.findIndex(m => m.id === msgId);
      if (idx >= 0) {
        const existing = next[idx];
        if (existing.final && !isFinal) return prev;
        if (existing.final && isFinal) return prev;
        next[idx] = {
          ...existing,
          text: t,
          final: isFinal || existing.final,
          streaming: !isFinal,
          ts: now,
          language: language ?? existing.language,
        };
      } else {
        // If a non-final active utterance exists with different id, replace it (same live caption).
        if (!isFinal) {
          const liveIdx = next.findIndex(m => m.role === 'user' && !m.final);
          if (liveIdx >= 0) {
            next[liveIdx] = { ...next[liveIdx], id: msgId, text: t, final: false, streaming: true, ts: now, language: language ?? next[liveIdx].language };
          } else {
            next.push({ id: msgId, role: 'user', text: t, ts: now, final: isFinal, streaming: !isFinal, language: language ?? null });
          }
        } else {
          // Final: drop any non-final user bubbles matching same text/prefix.
          next = next.filter(m => !(m.role === 'user' && !m.final));
          next.push({ id: msgId, role: 'user', text: t, ts: now, final: true, streaming: false, language: language ?? null });
        }
      }

      if (isFinal) {
        // Remove any duplicate final user messages with same normalized text.
        const seenFinal = new Set<string>();
        next = next.filter(m => {
          if (!(m.role === 'user' && m.final)) return true;
          const n = m.text.trim().replace(/\s+/g, ' ').toLowerCase();
          if (seenFinal.has(n)) return false;
          seenFinal.add(n);
          return true;
        });
      }

      return next;
    });

    if (isFinal) {
      committedUserUtterances.current.add(utteranceId);
      liveUserTextRef.current = { text: norm, ts: now };
      activeUserUtterance.current = null;
    } else {
      activeUserUtterance.current = utteranceId;
    }
  };

  const handleAssistantDelta = (responseId: string, seq: number, delta: string) => {
    if (!delta) return;
    const key = `asst:${responseId}:${seq}:${delta}`;
    if (dedupe(key)) return;
    setTranscript(prev => {
      const msgId = `asst-${responseId}`;
      const idx = prev.findIndex(m => m.id === msgId);
      const existingText = assistantStreams.current.get(responseId) || '';
      const nextText = existingText + delta;
      assistantStreams.current.set(responseId, nextText);
      if (idx >= 0) {
        const next = [...prev];
        next[idx] = { ...next[idx], text: nextText, streaming: true, final: false, ts: Date.now() };
        return next;
      }
      return [...prev, { id: msgId, role: 'assistant', text: nextText, ts: Date.now(), final: false, streaming: true }];
    });
  };

  const finalizeAssistant = (responseId: string, text?: string) => {
    const key = `asst-final:${responseId}:${text || ''}`;
    if (dedupe(key)) return;
    setTranscript(prev => {
      const msgId = `asst-${responseId}`;
      const idx = prev.findIndex(m => m.id === msgId);
      const finalText = (text ?? assistantStreams.current.get(responseId) ?? '').trim();
      assistantStreams.current.delete(responseId);
      if (idx >= 0) {
        const next = [...prev];
        next[idx] = { ...next[idx], text: finalText || next[idx].text, final: true, streaming: false, ts: Date.now() };
        return next;
      }
      if (finalText) return [...prev, { id: msgId, role: 'assistant', text: finalText, ts: Date.now(), final: true, streaming: false }];
      return prev;
    });
  };

  const attachRemoteAudio = (track: RemoteAudioTrack) => {
    const el = track.attach();
    el.style.display = 'none';
    audioRef.current?.appendChild(el);
  };

  const handleAgentEvent = (ev: AgentEvent) => {
    switch (ev.type) {
      case 'assistant_response_started':
        if (ev.response_id) {
          assistantStreams.current.set(ev.response_id, '');
          setStatus('thinking');
          setError('');
        }
        break;
      case 'assistant_text_delta':
        if (ev.response_id && typeof ev.sequence_number === 'number') {
          handleAssistantDelta(ev.response_id, ev.sequence_number, ev.text_delta || '');
          setStatus('speaking');
        }
        break;
      case 'assistant_response_completed':
        if (ev.response_id) finalizeAssistant(ev.response_id, ev.text);
        setStatus('listening');
        break;
      case 'assistant_response_error':
        if (ev.retrying) {
          // Non-terminal rate-limit retry status; keep assistant message live and informative.
          setError(ev.text || 'Rate limited. Retrying...');
          if (ev.response_id) {
            const rid = ev.response_id;
            const key = `asst-retry:${rid}:${ev.text || ''}`;
            if (!dedupe(key)) {
              setTranscript(prev => {
                const msgId = `asst-${rid}`;
                const idx = prev.findIndex(m => m.id === msgId);
                const text = ev.text || 'Rate limited. Retrying...';
                if (idx >= 0) {
                  const next = [...prev];
                  next[idx] = { ...next[idx], text, final: false, streaming: true, ts: Date.now() };
                  return next;
                }
                return [...prev, { id: msgId, role: 'assistant', text, ts: Date.now(), final: false, streaming: true }];
              });
            }
          }
          setStatus('thinking');
          break;
        }
        if (ev.response_id) finalizeAssistant(ev.response_id, ev.text || '[assistant error]');
        setStatus('error');
        setError(ev.text || 'Assistant response error');
        break;
      case 'transcript': {
        const role = ev.role || 'assistant';
        const text = ev.text || '';
        if (role === 'user') {
          const isFinal = ev.is_final === true;
          const utt = ev.utterance_id || activeUserUtterance.current || `utt-${Date.now()}`;
          // INTERIM: UI only. FINAL: committed transcript (backend also commits once).
          upsertUserTranscript(utt, text, isFinal, ev.language ?? ev.stt_language ?? null);
        } else if (role === 'assistant' && text) {
          const rid = ev.response_id || `fallback-${uid()}`;
          if (!assistantStreams.current.has(rid)) {
            assistantStreams.current.set(rid, text);
            finalizeAssistant(rid, text);
          }
        }
        break;
      }
      case 'screen_share_status':
        if (ev.text) appendSystem(`Screen: ${ev.text}`);
        break;
      case 'error':
        setError(ev.text || 'Error');
        break;
      default:
        break;
    }
  };

  const stopScreenShare = async (notify = true) => {
    if (screenStatus === 'stopping' || screenStatus === 'idle') return;
    setScreenStatus('stopping');
    try {
      const room = roomRef.current;
      const localTrack = screenLocalTrackRef.current;
      const mediaTrack = screenTrackRef.current;
      if (room && localTrack) {
        try { await room.localParticipant.unpublishTrack(localTrack); } catch {}
        localTrack.stop();
      }
      if (mediaTrack) {
        try { mediaTrack.stop(); } catch {}
      }
      screenTrackRef.current = null;
      screenLocalTrackRef.current = null;
      setScreenSharing(false);
      setScreenStatus('idle');
      if (notify) appendSystem('Screen sharing stopped');
    } catch (e: any) {
      setScreenStatus('error');
      setError(e?.message || String(e));
    }
  };

  const startScreenShare = async () => {
    const room = roomRef.current;
    if (!room || !connected) return;
    setError('');
    setScreenStatus('starting');
    try {
      const stream = await navigator.mediaDevices.getDisplayMedia({ video: true, audio: false });
      const [track] = stream.getVideoTracks();
      if (!track) throw new Error('No screen video track');
      screenTrackRef.current = track;
      track.onended = () => { void stopScreenShare(true); };
      const local = new LocalVideoTrack(track, undefined, false);
      screenLocalTrackRef.current = local;
      await room.localParticipant.publishTrack(local, { source: Track.Source.ScreenShare });
      setScreenSharing(true);
      setScreenStatus('active');
      appendSystem('Screen sharing started');
    } catch (e: any) {
      setScreenStatus('error');
      setError(e?.message || String(e));
    }
  };

  const start = async () => {
    setError('');
    setStatus('connecting');
    setTranscript([]);
    seenEventKeys.current.clear();
    assistantStreams.current.clear();
    activeUserUtterance.current = null;
    committedUserUtterances.current.clear();
    liveUserTextRef.current = null;
    try {
      const s = await api.createSession(proactive);
      setSession(s);
      if (roomRef.current) {
        try { await roomRef.current.disconnect(); } catch {}
      }
      const room = new Room({ adaptiveStream: true, dynacast: true });
      roomRef.current = room;

      room.on(RoomEvent.Connected, () => { setConnected(true); setStatus('listening'); });
      room.on(RoomEvent.Disconnected, () => {
        setConnected(false); setMicEnabled(false); setStatus('idle');
        void stopScreenShare(false);
      });
      room.on(RoomEvent.TrackSubscribed, (track) => {
        if (track.kind === Track.Kind.Audio) attachRemoteAudio(track as RemoteAudioTrack);
      });
      room.on(RoomEvent.TrackUnsubscribed, (track) => { track.detach().forEach(e => e.remove()); });
      room.on(RoomEvent.ActiveSpeakersChanged, (speakers: Participant[]) => {
        const remoteSpeaking = speakers.some(p => !p.isLocal);
        const localSpeaking = speakers.some(p => p.isLocal);
        if (remoteSpeaking) setStatus('speaking');
        else if (localSpeaking) setStatus('listening');
        else if (connected) setStatus('listening');
      });
      // Primary transcript path is backend agent-events (canonical). Ignore local TranscriptionReceived
      // to prevent duplicate/interim-as-final user messages.
      room.on(RoomEvent.TranscriptionReceived, (_segments, participant) => {
        if (participant?.isLocal) return;
      });
      room.on(RoomEvent.DataReceived, (payload, _p, _k, topic) => {
        try {
          const msg = JSON.parse(new TextDecoder().decode(payload)) as AgentEvent;
          if (topic === 'agent-events' || topic === 'transcript' || msg.type) handleAgentEvent(msg);
        } catch {}
      });

      try {
        // @ts-ignore - livekit-client v2 text stream handler
        room.registerTextStreamHandler?.('lk.transcription', async (reader: any, participantInfo: any) => {
          const isLocal = participantInfo.identity === s.identity;
          const text = await reader.readAll();
          // Canonical user transcripts come from backend agent-events. Local text stream is ignored.
          // Remote assistant text stream is fallback only when no assistant stream is active.
          if (!isLocal && text && assistantStreams.current.size === 0) {
            handleAgentEvent({ type: 'assistant_response_completed', response_id: `lk-${uid()}`, text, is_final: true });
          }
        });
      } catch {}

      await room.connect(s.livekit_url, s.token);
      await room.localParticipant.setMicrophoneEnabled(true);
      setMicEnabled(true);
      appendSystem(`Connected to room ${s.room_name}`);
    } catch (e: any) {
      setError(e?.message || String(e));
      setStatus('error');
    }
  };

  const stop = async () => {
    try {
      await stopScreenShare(false);
      if (session) await api.endSession(session.session_id).catch(() => {});
      await roomRef.current?.disconnect();
    } finally {
      roomRef.current = null;
      setSession(null);
      setConnected(false);
      setMicEnabled(false);
      setStatus('idle');
      setScreenStatus('idle');
    }
  };

  return (
    <div className="app">
      <div ref={audioRef} />
      <header className="header">
        <div>
          <h1>Proactive Voice Agent</h1>
          <p>LiveKit • ElectronHub Qwen3 Omni Flash • Sarvam Bulbul TTS</p>
        </div>
        <div className={`badge ${status}`}>{status}</div>
      </header>

      <main className="grid">
        <section className="panel main">
          <div className="controls">
            {!connected ? <button className="primary" onClick={start}>Start Conversation</button> :
              <button className="danger" onClick={stop}>End Conversation</button>}
            <button onClick={screenSharing ? () => void stopScreenShare(true) : () => void startScreenShare()} disabled={!connected || screenStatus === 'starting' || screenStatus === 'stopping'}>
              {screenSharing ? 'Stop Sharing' : 'Share Screen'}
            </button>
            <div className="stat"><span>Mic</span><strong>{micEnabled ? 'enabled' : 'off'}</strong></div>
            <div className="stat"><span>Screen</span><strong>{screenStatus}</strong></div>
            <div className="stat"><span>Connection</span><strong>{connected ? 'connected' : 'disconnected'}</strong></div>
          </div>
          {error && <div className="error">{error}</div>}
          <div className="transcript">
            {transcript.length === 0 && <div className="empty">Start a conversation to see live transcript.</div>}
            {transcript.map(m => (
              <div key={m.id} className={`msg ${m.role} ${m.final ? 'final' : 'partial'}`}>
                <div className="role">{m.role}{!m.final ? ' (live)' : ''}{m.language ? ` [${m.language}]` : ''}</div>
                <div className="text" lang={m.language || undefined}>{m.text}{m.streaming ? <span className="cursor">▍</span> : null}</div>
              </div>
            ))}
          </div>
        </section>

        <aside className="panel side">
          <h2>Settings</h2>
          <label className="toggle">
            <input type="checkbox" checked={proactive} onChange={e => setProactive(e.target.checked)} disabled={connected} />
            <span>Proactive mode</span>
          </label>
          <div className="kv"><span>Model</span><span>{config?.electronhub_model || '-'}</span></div>
          <div className="kv"><span>TTS</span><span>{config?.sarvam_tts_model || '-'}</span></div>
          <div className="kv"><span>Voice</span><span>{config?.sarvam_tts_speaker || '-'}</span></div>
          <div className="kv"><span>STT</span><span>{config?.stt_model || '-'}</span></div>
          <div className="kv"><span>Lang</span><span>{(config?.supported_languages || ['en','hi']).join(', ')}</span></div>
          <h2>Status</h2>
          <div className="kv"><span>LiveKit</span><span>{config?.livekit_configured ? 'configured' : 'missing'}</span></div>
          <div className="kv"><span>ElectronHub</span><span>{config?.electronhub_configured ? 'configured' : 'missing'}</span></div>
          <div className="kv"><span>Sarvam</span><span>{config?.sarvam_configured ? 'configured' : 'missing'}</span></div>
          <div className="kv"><span>Screen share</span><span>{screenSharing ? 'active' : 'inactive'}</span></div>
          <p className="note">Screen sharing uses browser getDisplayMedia and publishes to the existing LiveKit room. Visual context is sent only when you ask; no frames are persisted.</p>
        </aside>
      </main>
    </div>
  );
}
