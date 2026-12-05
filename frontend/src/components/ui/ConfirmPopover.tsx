import React from 'react';
import { Placement, Popover } from './Menu';
import { Button } from './Button';
import styles from './ConfirmPopover.module.css';
export interface ConfirmPopoverProps {
  open: boolean;
  anchorEl: HTMLElement | null;
  title: string;
  description?: React.ReactNode;
  confirmLabel: string;
  cancelLabel?: string;
  destructive?: boolean;
  loading?: boolean;
  placement?: Placement;
  onConfirm: () => void;
  onCancel: () => void;
}
export const ConfirmPopover: React.FC<ConfirmPopoverProps> = ({
  open,
  anchorEl,
  title,
  description,
  confirmLabel,
  cancelLabel = '取消',
  destructive = false,
  loading = false,
  placement = 'bottom-start',
  onConfirm,
  onCancel,
}) => (
  <Popover
    open={open}
    anchorEl={anchorEl}
    onClose={loading ? undefined : onCancel}
    placement={placement}
    initialFocus="auto"
    aria-label={title}
  >
    <div className={styles.panel}>
      <p className={styles.title}>{title}</p>
      {description && <p className={styles.description}>{description}</p>}
      <div className={styles.actions}>
        <Button size="sm" variant="secondary" onClick={onCancel} disabled={loading} data-autofocus={destructive || undefined}>
          {cancelLabel}
        </Button>
        <Button
          size="sm"
          variant={destructive ? 'danger' : 'primary'}
          onClick={onConfirm}
          loading={loading}
          data-autofocus={destructive ? undefined : true}
        >
          {confirmLabel}
        </Button>
      </div>
    </div>
  </Popover>
);