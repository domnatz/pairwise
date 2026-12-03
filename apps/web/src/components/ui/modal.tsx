"use client";

import { useEffect, useId, useRef } from "react";
import { XMarkIcon } from "@heroicons/react/24/outline";
import { Button } from "./button";

export function Modal({
  title,
  close,
  children,
}: {
  title: string;
  close: () => void;
  children: React.ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  useEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      onCancel={(event) => {
        event.preventDefault();
        event.stopPropagation();
        close();
      }}
    >
      <div className="modal-header">
        <h2 id={titleId}>{title}</h2>
        <Button
          type="button"
          variant="ghost"
          onClick={close}
          aria-label="Close dialog"
        >
          <XMarkIcon width={20} height={20} />
        </Button>
      </div>
      {children}
    </dialog>
  );
}
