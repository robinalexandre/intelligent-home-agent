/**
 * Where the user writes: text, files (picked, pasted, dropped or a photo), and voice
 * messages. The microphone records on a tap until Envoyer, or while held, sent on
 * release; its timer and waveform show what is heard. Entrée sends, Maj + Entrée breaks
 * the line, Échap stops the assistant while it works.
 */

import { forwardRef, useImperativeHandle, useRef, useState, type ClipboardEvent, type KeyboardEvent } from 'react';
import type { ChatMessage, Upload } from '../../api/chat';
import { isHubError } from '../../api/errors';
import { Icon } from '../../design/Icon';
import { errorMessage } from '../../shared/copy';
import { base64Of, clockOf, filesProblem, size } from './chatModel';
import { chatCopy } from './copy';
import { quoteText, whoSaid } from './parts';
import { supported, useRecorder, type Recording } from './voice';

export interface ComposerHandle {
  addFiles: (files: File[]) => void;
  focus: () => void;
}

interface ComposerProps {
  onSend: (text: string, files: Upload[], replyTo?: string) => Promise<unknown>;
  replyTo?: ChatMessage | null;
  onCancelReply?: () => void;
  onStop: () => void;
  working: boolean;
  voice: { transcription: boolean; max_seconds: number } | undefined;
  disabled?: boolean;
}

const HOLD_MS = 350;

export const Composer = forwardRef<ComposerHandle, ComposerProps>(function Composer(
  { onSend, replyTo = null, onCancelReply, onStop, working, voice, disabled = false },
  ref,
) {
  const [text, setText] = useState('');
  const [files, setFiles] = useState<File[]>([]);
  const [problem, setProblem] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const input = useRef<HTMLTextAreaElement>(null);
  const picker = useRef<HTMLInputElement>(null);
  const camera = useRef<HTMLInputElement>(null);
  const recorder = useRecorder(voice?.max_seconds ?? 300);
  const pressed = useRef<number | null>(null);
  const canRecord = !!voice?.transcription && supported();

  const addFiles = (more: File[]) => {
    if (!more.length) return;
    const next = [...files, ...more];
    const issue = filesProblem(next);
    setProblem(issue);
    if (!issue) setFiles(next);
  };

  useImperativeHandle(ref, () => ({ addFiles, focus: () => input.current?.focus() }));

  async function submit() {
    const body = text.trim();
    if ((!body && !files.length) || sending || disabled) return;
    setSending(true);
    setProblem(null);
    try {
      const uploads = await Promise.all(
        files.map(async (file) => ({
          name: file.name || 'photo.jpg',
          mimetype: file.type || 'application/octet-stream',
          data: await base64Of(file),
        })),
      );
      await onSend(body, uploads, replyTo?.id);
      setText('');
      setFiles([]);
      onCancelReply?.();
    } catch (error) {
      setProblem(isHubError(error) ? errorMessage(error) : chatCopy.composer.failed);
    } finally {
      setSending(false);
      input.current?.focus();
    }
  }

  async function sendVoice(recording: Recording | null) {
    if (!recording) return;
    setSending(true);
    setProblem(null);
    try {
      const extension = recording.mimetype.includes('mp4') ? 'm4a' : recording.mimetype.includes('ogg') ? 'ogg' : 'webm';
      await onSend('', [{ name: `voice.${extension}`, mimetype: recording.mimetype, data: await base64Of(recording.blob) }], replyTo?.id);
      onCancelReply?.();
    } catch (error) {
      setProblem(isHubError(error) ? errorMessage(error) : chatCopy.composer.failed);
    } finally {
      setSending(false);
    }
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      void submit();
    } else if (event.key === 'Escape' && working) {
      event.preventDefault();
      onStop();
    } else if (event.key === 'Escape' && replyTo) {
      event.preventDefault();
      onCancelReply?.();
    }
  }

  function onPaste(event: ClipboardEvent<HTMLTextAreaElement>) {
    const pasted = [...event.clipboardData.files];
    if (pasted.length) {
      event.preventDefault();
      addFiles(pasted);
    }
  }

  const explainMic = () => setProblem(supported() ? chatCopy.voice.unavailable : chatCopy.voice.unsupported);
  const onMicDown = () => {
    if (!canRecord) return explainMic();
    if (recorder.status !== 'idle') return;
    pressed.current = Date.now();
    void recorder.start((recording) => void sendVoice(recording));
  };
  const onMicUp = () => {
    const since = pressed.current;
    pressed.current = null;
    // Held: sent on release. A tap leaves it recording, with its own buttons.
    if (since !== null && Date.now() - since >= HOLD_MS) void recorder.stop(true).then(sendVoice);
  };

  const recording = recorder.status === 'recording';
  const empty = !text.trim() && !files.length;

  return (
    <div className="composer">
      {replyTo ? (
        <div className="composer__quote">
          <Icon name="reply" size={14} />
          <div className="composer__quote-body">
            <span className="composer__quote-who t-caption">{chatCopy.composer.replyingTo(whoSaid(replyTo))}</span>
            <span className="composer__quote-text t-footnote">{quoteText(replyTo)}</span>
          </div>
          <button
            type="button"
            className="button button--icon"
            aria-label={chatCopy.composer.cancelReply}
            title={chatCopy.composer.cancelReply}
            onClick={() => onCancelReply?.()}
          >
            <Icon name="close" size={12} />
          </button>
        </div>
      ) : null}
      {files.length ? (
        <ul className="composer__files" aria-label={chatCopy.composer.attach}>
          {files.map((file, index) => (
            <li key={`${file.name}-${index}`} className="composer__file">
              <Icon name={file.type.startsWith('image/') ? 'photo' : 'paperclip'} size={13} />
              <span className="composer__file-name">{file.name || 'photo.jpg'}</span>
              <span className="t-caption t-secondary">{size(file.size)}</span>
              <button
                type="button"
                className="button button--icon"
                aria-label={chatCopy.composer.remove(file.name)}
                onClick={() => setFiles((current) => current.filter((_, i) => i !== index))}
              >
                <Icon name="close" size={12} />
              </button>
            </li>
          ))}
        </ul>
      ) : null}
      {recording ? (
        <div className="composer__recording" role="status" aria-label={chatCopy.voice.recording}>
          <button
            type="button"
            className="button button--icon"
            onClick={() => void recorder.stop(false)}
            aria-label={chatCopy.voice.cancel}
          >
            <Icon name="trash" size={16} />
          </button>
          <span className="composer__rec-dot" aria-hidden="true" />
          <span className="composer__rec-time t-rounded">{clockOf(recorder.seconds)}</span>
          <span className="composer__wave" aria-hidden="true">
            {recorder.levels.map((level, index) => (
              <span key={index} style={{ transform: `scaleY(${0.12 + level * 0.88})` }} />
            ))}
          </span>
          <button
            type="button"
            className="composer__send"
            onClick={() => void recorder.stop(true).then(sendVoice)}
            aria-label={chatCopy.voice.send}
          >
            <Icon name="arrowUp" size={16} />
          </button>
        </div>
      ) : (
        <div className="composer__row">
          <button
            type="button"
            className="button button--icon composer__tool"
            onClick={() => picker.current?.click()}
            aria-label={chatCopy.composer.attach}
            title={chatCopy.composer.attach}
            disabled={disabled}
          >
            <Icon name="paperclip" size={17} />
          </button>
          <button
            type="button"
            className="button button--icon composer__tool composer__camera"
            onClick={() => camera.current?.click()}
            aria-label={chatCopy.composer.photo}
            title={chatCopy.composer.photo}
            disabled={disabled}
          >
            <Icon name="camera" size={17} />
          </button>
          <textarea
            ref={input}
            className="composer__input"
            rows={1}
            value={text}
            placeholder={chatCopy.composer.placeholder}
            aria-label={chatCopy.composer.label}
            aria-describedby="composer-hint"
            onChange={(event) => setText(event.target.value)}
            onKeyDown={onKeyDown}
            onPaste={onPaste}
            maxLength={4000}
            disabled={disabled}
          />
          {empty && voice ? (
            <button
              type="button"
              className="button button--icon composer__tool composer__mic"
              onPointerDown={onMicDown}
              onPointerUp={onMicUp}
              onPointerLeave={() => pressed.current !== null && onMicUp()}
              onKeyDown={(event) => {
                if (event.key === 'Enter' || event.key === ' ') {
                  event.preventDefault();
                  if (!canRecord) explainMic();
                  else void recorder.start((rec) => void sendVoice(rec));
                }
              }}
              aria-label={chatCopy.voice.record}
              title={canRecord ? chatCopy.voice.recordHint : supported() ? chatCopy.voice.unavailable : chatCopy.voice.unsupported}
              aria-disabled={!canRecord || disabled}
              disabled={recorder.status === 'asking'}
            >
              <Icon name="mic" size={17} />
            </button>
          ) : (
            <button
              type="button"
              className="composer__send"
              onClick={() => void submit()}
              disabled={empty || sending || disabled}
              aria-label={chatCopy.composer.send}
            >
              <Icon name={sending ? 'running' : 'arrowUp'} size={16} />
            </button>
          )}
        </div>
      )}
      <input
        ref={picker}
        type="file"
        multiple
        hidden
        accept="image/*,application/pdf,text/*,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.odt,.ods,.odp,.pages,.numbers,.key"
        onChange={(event) => {
          addFiles([...(event.target.files ?? [])]);
          event.target.value = '';
        }}
      />
      <input
        ref={camera}
        type="file"
        hidden
        accept="image/*"
        capture="environment"
        onChange={(event) => {
          addFiles([...(event.target.files ?? [])]);
          event.target.value = '';
        }}
      />
      {problem || recorder.problem ? (
        <p className="composer__problem t-footnote" role="alert">
          {problem ?? recorder.problem}
        </p>
      ) : (
        <p id="composer-hint" className="composer__hint t-caption">
          {chatCopy.composer.hint}
        </p>
      )}
    </div>
  );
});
