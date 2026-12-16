/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useRef } from "react";
import { observer } from "mobx-react";
import { useParams } from "next/navigation";
// hooks
import { usePowerK } from "@/hooks/store/use-power-k";
// local imports
import { detectContextFromURL } from "./core/context-detector";
import { ShortcutHandler } from "./core/shortcut-handler";
import { commandsSignature, stabilizeCommands } from "./core/stable-commands";
import type { TPowerKCommandConfig, TPowerKContext } from "./core/types";
import { ShortcutsModal } from "./ui/modal/shortcuts-root";

type GlobalShortcutsProps = {
  context: TPowerKContext;
  commands: TPowerKCommandConfig[];
};

/**
 * Global shortcuts component - sets up keyboard listeners and context detection
 * Should be mounted once at the app root level
 */
export const GlobalShortcutsProvider = observer(function GlobalShortcutsProvider(props: GlobalShortcutsProps) {
  const { context, commands } = props;
  // router
  const params = useParams();
  // store hooks
  const { commandRegistry, isShortcutsListModalOpen, setActiveContext, togglePowerKModal, toggleShortcutsListModal } =
    usePowerK();

  // Detect context from URL and update store
  useEffect(() => {
    const detected = detectContextFromURL(params);
    setActiveContext(detected);
  }, [params, setActiveContext]);

  // Register commands. `commands` is rebuilt on every render, but usually only its callbacks change
  // (fork: switching the side panel re-registered ~80 commands). Keep the latest callbacks in a ref
  // and swap the registry's set only when ids, titles, shortcuts or icons change.
  const latestCommandsRef = useRef(new Map<string, TPowerKCommandConfig>());
  const commandsRef = useRef(commands);
  // runs before the effect below, so the registry always sees this render's commands
  useEffect(() => {
    commandsRef.current = commands;
    latestCommandsRef.current = new Map(commands.map((command) => [command.id, command]));
  }, [commands]);
  const signature = commandsSignature(commands);
  const registeredSignatureRef = useRef<string | null>(null);
  useEffect(() => {
    if (registeredSignatureRef.current === signature) {
      // same set, new callbacks: they are already read through `latestCommandsRef`
      commandRegistry.touch();
      return;
    }
    registeredSignatureRef.current = signature;
    commandRegistry.replaceAll(stabilizeCommands(commandsRef.current, latestCommandsRef));
  }, [commandRegistry, signature, commands]);

  // Store context in ref to avoid recreation on context changes
  const contextRef = useRef(context);
  useEffect(() => {
    contextRef.current = context;
  }, [context]);

  // Store handler in ref to avoid recreation on context changes
  const handlerRef = useRef<ShortcutHandler | null>(null);

  // Setup global shortcut handler - only recreate when commandRegistry or togglePowerKModal changes
  useEffect(() => {
    // Clean up previous handler if it exists
    if (handlerRef.current) {
      document.removeEventListener("keydown", handlerRef.current.handleKeyDown);
      handlerRef.current.destroy();
    }

    // Create new handler with function that reads from ref
    handlerRef.current = new ShortcutHandler(
      commandRegistry,
      () => contextRef.current,
      () => togglePowerKModal(true),
      () => togglePowerKModal()
    );

    document.addEventListener("keydown", handlerRef.current.handleKeyDown);

    return () => {
      if (handlerRef.current) {
        document.removeEventListener("keydown", handlerRef.current.handleKeyDown);
        handlerRef.current.destroy();
        handlerRef.current = null;
      }
    };
  }, [commandRegistry, togglePowerKModal]);

  return <ShortcutsModal isOpen={isShortcutsListModalOpen} onClose={() => toggleShortcutsListModal(false)} />;
});
