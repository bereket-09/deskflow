/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { InputRule, PasteRule } from "@tiptap/core";
import { ReactNodeViewRenderer } from "@tiptap/react";
import { v4 as uuidv4 } from "uuid";
import type { Schema } from "@tiptap/pm/model";
// types
import type { TMentionHandler } from "@/types";
// extension config
import { CustomMentionExtensionConfig, WORK_ITEM_MENTION_ENTITY } from "./extension-config";
// node view
import type { MentionNodeViewProps } from "./mention-node-view";
import { MentionNodeView } from "./mention-node-view";
// utils
import { renderMentionsDropdown } from "./utils";

// a ticket key: project identifier in capitals, dash, number (not part of a longer word or key)
const KEY = "[A-Z][A-Z0-9_]{0,9}-\\d{1,9}";
const KEY_PREFIX = "(?<![\\w-])";

function createKeyNode(schema: Schema, nodeName: string, key: string) {
  return schema.nodes[nodeName].create({
    id: uuidv4(),
    entity_identifier: key,
    entity_name: WORK_ITEM_MENTION_ENTITY,
  });
}

export function CustomMentionExtension(props: TMentionHandler) {
  const { searchCallback, renderComponent, getMentionedEntityDetails, isWorkItemKey } = props;
  return CustomMentionExtensionConfig.extend({
    addOptions(this) {
      return {
        ...this.parent!(),
        renderComponent,
        getMentionedEntityDetails,
        isWorkItemKey,
      };
    },

    // typing "CTM-34 " or pasting text with ticket keys turns the keys into work item smart links
    addInputRules() {
      if (!isWorkItemKey) return [];
      return [
        new InputRule({
          find: new RegExp(`${KEY_PREFIX}(${KEY}) $`),
          handler: ({ state, range, match }) => {
            const key = match[1].toUpperCase();
            if (!isWorkItemKey(key)) return null;
            const start = range.from + match[0].indexOf(match[1]);
            state.tr.replaceWith(start, range.to, [
              createKeyNode(state.schema, this.name, key),
              state.schema.text(" "),
            ]);
            return undefined;
          },
        }),
      ];
    },

    addPasteRules() {
      if (!isWorkItemKey) return [];
      return [
        new PasteRule({
          find: new RegExp(`${KEY_PREFIX}(${KEY})(?![\\w-])`, "g"),
          handler: ({ state, range, match }) => {
            const key = match[1].toUpperCase();
            if (!isWorkItemKey(key)) return null;
            const start = range.from + match[0].indexOf(match[1]);
            state.tr.replaceWith(start, range.to, createKeyNode(state.schema, this.name, key));
            return undefined;
          },
        }),
      ];
    },

    addNodeView() {
      return ReactNodeViewRenderer((nodeViewProps) => (
        <MentionNodeView {...nodeViewProps} node={nodeViewProps.node as MentionNodeViewProps["node"]} />
      ));
    },
  }).configure({
    suggestion: {
      render: renderMentionsDropdown({
        searchCallback,
      }),
      allowSpaces: true,
    },
  });
}
