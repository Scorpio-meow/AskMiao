import React, { useRef, useEffect, useLayoutEffect, useState, useCallback, useId } from 'react';
import { ChatInputAreaProps, ChatAttachment } from './types';
import { Tooltip, Icon } from '../../components/ui';
import { skillService, EnabledSkill, ChatMode } from '../../services/api';
import { AttachmentKind, describeAttachmentType, formatFileSize, isCompositionEchoEnter, isImageAttachment, isImeComposition, skillSuggestionsFor } from './chatFormat';
import styles from './ChatInputArea.module.css';
const ATTACHMENT_KIND_CLASS: Record<AttachmentKind, string> = {
  pdf: styles.badgePdf,
  doc: styles.badgeDoc,
  sheet: styles.badgeSheet,
  slide: styles.badgeSlide,
  code: styles.badgeCode,
  other: '',
};
const canAutoFocus = () => window.matchMedia('(pointer: fine)').matches;
const supportsFieldSizing = typeof CSS !== 'undefined' && CSS.supports('field-sizing', 'content');
const MAX_SKILL_SUGGESTIONS = 8;
const IME_ENTER_GUARD_MS = 150;
const CHAT_MODES: Array<{ value: ChatMode; label: string }> = [
  { value: 'research', label: '查證' },
  { value: 'agent', label: '代理' },
];
const MAX_ATTACHMENT_BYTES = 15 * 1024 * 1024;
const ACCEPTED_EXTENSIONS = ['png', 'jpg', 'jpeg', 'webp', 'gif', 'pdf', 'doc', 'docx', 'ppt', 'pptx', 'xls', 'xlsx', 'csv', 'txt', 'md', 'json', 'js', 'ts', 'py', 'html', 'css'];
const ACCEPT_ATTRIBUTE = ACCEPTED_EXTENSIONS.map((extension) => `.${extension}`).join(',');
const WAITING_HINTS = {
  question: '請先在上方的卡片回答問題，回答才會繼續產生',
  approval: '請先在上方的卡片允許或拒絕，回答才會繼續產生',
};
const BUSY_ELSEWHERE_HINTS = {
  question: '正在等你回答問題，回答後才會繼續產生',
  approval: '正在等你允許或拒絕，決定後才會繼續產生',
};
const BUSY_ELSEWHERE_GENERATING = '的回答仍在產生中，完成後才能傳送';
const extensionOf = (filename: string): string => filename.split('.').pop()?.toLowerCase() || '';
const carriesFiles = (event: DragEvent): boolean => Boolean(event.dataTransfer?.types.includes('Files'));
let attachmentSequence = 0;
export const readAttachment = (file: File): Promise<ChatAttachment | null> =>
  new Promise((resolve) => {
    const reader = new FileReader();
    reader.onload = () => {
      attachmentSequence += 1;
      resolve({
        id: `attachment-${attachmentSequence}`,
        filename: file.name,
        file_type: file.type || 'application/octet-stream',
        file_size: file.size,
        data_url: reader.result as string,
        file,
      });
    };
    reader.onerror = () => resolve(null);
    reader.readAsDataURL(file);
  });
export const ChatInputArea: React.FC<ChatInputAreaProps> = ({
  value,
  onChange,
  onSend,
  onStop,
  sending,
  streamingHere,
  busyElsewhere,
  onOpenBusyConversation,
  waitingFor = null,
  focusSignal = 0,
  disabled = false,
  attachments = [],
  onAddAttachments,
  onRemoveAttachment,
  onRejectAttachments,
  webSearchAvailable,
  allowWeb,
  onToggleAllowWeb,
  chatMode,
  onSelectChatMode,
}) => {
  const suggestionsId = useId();
  const hintId = useId();
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [isDragging, setIsDragging] = useState(false);
  const [skills, setSkills] = useState<EnabledSkill[]>([]);
  const [activeSkillIndex, setActiveSkillIndex] = useState(0);
  const [dismissedCommand, setDismissedCommand] = useState<string | null>(null);
  const compositionEndedAtRef = useRef(0);
  useEffect(() => {
    let cancelled = false;
    skillService.getEnabledSkills()
      .then((res) => {
        if (!cancelled) setSkills(res.skills);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);
  const skillSuggestions = skillSuggestionsFor(value, skills, dismissedCommand, MAX_SKILL_SUGGESTIONS);
  const suggestionsOpen = skillSuggestions.length > 0 && !disabled;
  const highlightedSkill = suggestionsOpen ? Math.min(activeSkillIndex, skillSuggestions.length - 1) : -1;
  const optionId = (name: string) => `${suggestionsId}-${name}`;
  const chooseSkill = (name: string) => {
    onChange(`/${name} `);
    setActiveSkillIndex(0);
    textareaRef.current?.focus();
  };
  const processFiles = useCallback(async (files: FileList | File[]) => {
    const candidates = Array.from(files);
    const unsupported = candidates.filter((file) => !ACCEPTED_EXTENSIONS.includes(extensionOf(file.name)));
    const supported = candidates.filter((file) => !unsupported.includes(file));
    const tooLarge = supported.filter((file) => file.size > MAX_ATTACHMENT_BYTES);
    const accepted = supported.filter((file) => file.size <= MAX_ATTACHMENT_BYTES);
    const results = await Promise.all(accepted.map(readAttachment));
    const unreadable = accepted.filter((_, index) => results[index] === null);
    const names = (list: File[]) => list.map((file) => file.name).join('、');
    const problems = [
      unsupported.length > 0 && `不支援這種檔案：${names(unsupported)}`,
      tooLarge.length > 0 && `單一附件不可超過 ${MAX_ATTACHMENT_BYTES / (1024 * 1024)} MiB：${names(tooLarge)}`,
      unreadable.length > 0 && `無法讀取檔案：${names(unreadable)}`,
    ].filter((problem): problem is string => Boolean(problem));
    if (problems.length > 0) {
      onRejectAttachments?.(problems.join('；'));
    }
    const attachmentsRead = results.filter((result): result is ChatAttachment => result !== null);
    if (attachmentsRead.length > 0) {
      onAddAttachments?.(attachmentsRead);
    }
  }, [onAddAttachments, onRejectAttachments]);
  const hasContent = Boolean(value.trim()) || attachments.length > 0;
  const canSend = hasContent && !sending && !disabled;
  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (isImeComposition({ isComposing: e.nativeEvent.isComposing, keyCode: e.keyCode })) return;
    if (e.key === 'Enter' && compositionEndedAtRef.current > 0) {
      const sinceComposition = performance.now() - compositionEndedAtRef.current;
      compositionEndedAtRef.current = 0;
      if (isCompositionEchoEnter(sinceComposition, IME_ENTER_GUARD_MS)) {
        e.preventDefault();
        return;
      }
    }
    if (suggestionsOpen) {
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        const step = e.key === 'ArrowDown' ? 1 : -1;
        setActiveSkillIndex((highlightedSkill + step + skillSuggestions.length) % skillSuggestions.length);
        return;
      }
      if (e.key === 'Enter' || e.key === 'Tab') {
        e.preventDefault();
        chooseSkill(skillSuggestions[highlightedSkill].name);
        return;
      }
      if (e.key === 'Escape') {
        e.preventDefault();
        setDismissedCommand(value);
        return;
      }
    }
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      if (canSend) {
        onSend();
      }
    }
  };
  const handlePaste = (e: React.ClipboardEvent<HTMLTextAreaElement>) => {
    const items = e.clipboardData?.items;
    if (!items || e.clipboardData.getData('text/plain')) return;
    const pastedFiles: File[] = [];
    for (let i = 0; i < items.length; i++) {
      const item = items[i];
      if (item.type.indexOf('image') !== -1 || item.kind === 'file') {
        const file = item.getAsFile();
        if (file) {
          pastedFiles.push(file);
        }
      }
    }
    if (pastedFiles.length > 0) {
      e.preventDefault();
      processFiles(pastedFiles);
    }
  };
  useEffect(() => {
    const handleDragOver = (event: DragEvent) => {
      if (!carriesFiles(event)) return;
      event.preventDefault();
      setIsDragging(true);
    };
    const handleDragLeave = (event: DragEvent) => {
      if (event.relatedTarget === null) setIsDragging(false);
    };
    const handleDrop = (event: DragEvent) => {
      if (!carriesFiles(event)) return;
      event.preventDefault();
      setIsDragging(false);
      if (!disabled && event.dataTransfer && event.dataTransfer.files.length > 0) {
        processFiles(event.dataTransfer.files);
      }
    };
    window.addEventListener('dragover', handleDragOver);
    window.addEventListener('dragleave', handleDragLeave);
    window.addEventListener('drop', handleDrop);
    return () => {
      window.removeEventListener('dragover', handleDragOver);
      window.removeEventListener('dragleave', handleDragLeave);
      window.removeEventListener('drop', handleDrop);
    };
  }, [disabled, processFiles]);
  const handleFileInputChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files.length > 0) {
      processFiles(e.target.files);
      e.target.value = '';
    }
  };
  useLayoutEffect(() => {
    const textarea = textareaRef.current;
    if (supportsFieldSizing || !textarea) return;
    textarea.style.height = 'auto';
    const maxHeight = parseFloat(getComputedStyle(textarea).maxHeight);
    const nextHeight = Number.isNaN(maxHeight) ? textarea.scrollHeight : Math.min(textarea.scrollHeight, maxHeight);
    textarea.style.height = `${nextHeight}px`;
    textarea.style.overflowY = textarea.scrollHeight > nextHeight ? 'auto' : 'hidden';
  }, [value]);
  useEffect(() => {
    if (sending || !canAutoFocus()) return;
    const active = document.activeElement;
    if (!active || active === document.body) {
      textareaRef.current?.focus();
    }
  }, [sending]);
  useEffect(() => {
    if (focusSignal > 0 && canAutoFocus()) {
      textareaRef.current?.focus();
    }
  }, [focusSignal]);
  const hint = waitingFor
    ? WAITING_HINTS[waitingFor]
    : streamingHere
      ? '回答產生中，可以先輸入下一個問題'
      : null;
  return (
    <div className={styles.container}>
      <div className={styles.composerArea}>
        {suggestionsOpen && (
          <ul id={suggestionsId} className={styles.skillSuggestions} role="listbox" aria-label="可使用的技能">
            {skillSuggestions.map((skill, idx) => (
              <li
                key={skill.name}
                id={optionId(skill.name)}
                role="option"
                aria-selected={idx === highlightedSkill}
                className={`${styles.skillOption} ${idx === highlightedSkill ? styles.skillOptionActive : ''}`}
                onMouseDown={(e) => {
                  e.preventDefault();
                  chooseSkill(skill.name);
                }}
                onMouseEnter={() => setActiveSkillIndex(idx)}
              >
                <span className={styles.skillOptionName}>/{skill.name}</span>
                <span className={styles.skillOptionDescription}>{skill.description}</span>
              </li>
            ))}
          </ul>
        )}
        <div className={`${styles.composer} ${isDragging ? styles.dropActive : ''} ${disabled ? styles.composerDisabled : ''}`}>
          {attachments.length > 0 && (
            <ul className={styles.attachmentList} role="list" aria-label="待傳送的附件">
              {attachments.map((att, idx) => {
                if (isImageAttachment(att) && att.data_url) {
                  return (
                    <li key={att.id || idx} className={styles.imagePreview}>
                      <img src={att.data_url} alt={att.filename} className={styles.imagePreviewThumb} />
                      <button
                        type="button"
                        className={styles.removeImageButton}
                        onClick={() => onRemoveAttachment && onRemoveAttachment(idx)}
                        aria-label={`移除圖片 ${att.filename}`}
                      >
                        <Icon name="close" size={12} />
                      </button>
                    </li>
                  );
                }
                const badge = describeAttachmentType(att.filename);
                return (
                  <li key={att.id || idx} className={styles.filePreview}>
                    <span className={`${styles.fileBadge} ${ATTACHMENT_KIND_CLASS[badge.kind]}`}>
                      {badge.label}
                    </span>
                    <span className={styles.fileInfo}>
                      <span className={styles.fileName} title={att.filename}>{att.filename}</span>
                      {att.file_size && <span className={styles.fileSize}>{formatFileSize(att.file_size)}</span>}
                    </span>
                    <button
                      type="button"
                      className={styles.removeFileButton}
                      onClick={() => onRemoveAttachment && onRemoveAttachment(idx)}
                      aria-label={`移除檔案 ${att.filename}`}
                    >
                      <Icon name="close" size={14} />
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
          <textarea
            ref={textareaRef}
            rows={1}
            className={styles.textarea}
            placeholder="輸入你的問題..."
            aria-label="輸入訊息"
            aria-describedby={hint || busyElsewhere ? hintId : undefined}
            value={value}
            onChange={(e) => {
              onChange(e.target.value);
              setActiveSkillIndex(0);
            }}
            onKeyDown={handleKeyDown}
            onCompositionEnd={() => {
              compositionEndedAtRef.current = performance.now();
            }}
            aria-autocomplete={skills.length > 0 ? 'list' : undefined}
            aria-controls={suggestionsOpen ? suggestionsId : undefined}
            aria-activedescendant={suggestionsOpen ? optionId(skillSuggestions[highlightedSkill].name) : undefined}
            onPaste={handlePaste}
            disabled={disabled}
          />
          <input
            type="file"
            ref={fileInputRef}
            className={styles.hiddenFileInput}
            multiple
            accept={ACCEPT_ATTRIBUTE}
            onChange={handleFileInputChange}
          />
          <div className={styles.toolSlot}>
            <Tooltip title="上傳檔案或圖片（也可以貼上截圖或拖曳檔案）" className={styles.attachSlot}>
              <button
                type="button"
                className={styles.attachButton}
                onClick={() => fileInputRef.current?.click()}
                disabled={disabled}
                aria-label="上傳檔案或圖片"
              >
                <Icon name="add" size={19} />
              </button>
            </Tooltip>
            {webSearchAvailable && (
              <Tooltip
                title={allowWeb ? '允許搜尋網路與讀取網頁，點一下關閉' : '目前不搜尋網路、不讀取網頁，點一下允許'}
                className={styles.attachSlot}
              >
                <button
                  type="button"
                  className={`${styles.webToggle} ${allowWeb ? styles.webToggleOn : ''}`}
                  onClick={onToggleAllowWeb}
                  disabled={disabled}
                  aria-pressed={allowWeb}
                  aria-label="上網查資料"
                >
                  <Icon name="language" size={16} />
                  <span className={styles.webToggleLabel}>上網</span>
                </button>
              </Tooltip>
            )}
            {chatMode && onSelectChatMode && (
              <Tooltip title="查證：查資料後回答；代理：規劃並完成多步驟的任務" className={styles.attachSlot}>
                <div
                  className={styles.modeSwitch}
                  role="radiogroup"
                  aria-label="對話模式"
                  data-mode={chatMode}
                  onKeyDown={(e) => {
                    if (!['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(e.key)) return;
                    e.preventDefault();
                    const next = chatMode === 'agent' ? 'research' : 'agent';
                    onSelectChatMode(next);
                    e.currentTarget.querySelector<HTMLButtonElement>(`[data-value="${next}"]`)?.focus();
                  }}
                >
                  <span className={styles.modeThumb} aria-hidden="true" />
                  {CHAT_MODES.map((mode) => (
                    <button
                      key={mode.value}
                      type="button"
                      role="radio"
                      aria-checked={chatMode === mode.value}
                      tabIndex={chatMode === mode.value ? 0 : -1}
                      data-value={mode.value}
                      className={`${styles.modeOption} ${chatMode === mode.value ? styles.modeOptionActive : ''}`}
                      onClick={() => onSelectChatMode(mode.value)}
                      disabled={disabled}
                    >
                      {mode.label}
                    </button>
                  ))}
                </div>
              </Tooltip>
            )}
          </div>
          {streamingHere ? (
            <Tooltip key="stop" title="停止產生回答" className={styles.sendSlot}>
              <button
                type="button"
                className={`${styles.sendButton} ${styles.stopButton}`}
                onClick={(e) => {
                  if (e.detail <= 1) onStop();
                }}
                aria-label="停止產生回答"
              >
                <Icon name="stop" size={14} />
              </button>
            </Tooltip>
          ) : (
            <Tooltip key="send" title="傳送訊息 (Enter)" className={styles.sendSlot}>
              <button
                type="button"
                className={`${styles.sendButton} ${canSend ? styles.sendButtonActive : ''}`}
                onClick={onSend}
                disabled={!canSend}
                aria-label="傳送訊息"
              >
                <Icon name="arrow-up" size={18} />
              </button>
            </Tooltip>
          )}
          {isDragging && (
            <div className={styles.dropOverlay} aria-hidden="true">
              <Icon name="upload" size={18} />
              <span>放開以附加檔案</span>
            </div>
          )}
        </div>
        <div className={styles.hintRow}>
          {busyElsewhere ? (
            <span className={`${styles.hint} ${styles.hintActive} ${styles.busyHint}`} id={hintId}>
              <span className={styles.busyText}>
                「{busyElsewhere.title}」{busyElsewhere.waitingFor ? BUSY_ELSEWHERE_HINTS[busyElsewhere.waitingFor] : BUSY_ELSEWHERE_GENERATING}
              </span>
              {busyElsewhere.conversationId !== null && (
                <button
                  type="button"
                  className={styles.hintAction}
                  onClick={() => onOpenBusyConversation(busyElsewhere.conversationId as number)}
                >
                  回到該對話
                </button>
              )}
              <button type="button" className={styles.hintAction} onClick={onStop}>
                停止產生
              </button>
            </span>
          ) : hint ? (
            <span className={`${styles.hint} ${styles.hintActive}`} id={hintId}>{hint}</span>
          ) : (
            <span className={styles.hint}>
              可貼上截圖或拖曳檔案{skills.length > 0 && '，輸入 / 指定技能'}
            </span>
          )}
          {!sending && <span className={`${styles.hint} ${styles.keyboardHint}`}>按 Enter 傳送，Shift + Enter 換行</span>}
        </div>
      </div>
    </div>
  );
};
export default ChatInputArea;