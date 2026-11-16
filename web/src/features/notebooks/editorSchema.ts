import { Extension, Node, mergeAttributes } from "@tiptap/core";
import StarterKit from "@tiptap/starter-kit";
import { TableKit } from "@tiptap/extension-table";
import {
  Details,
  DetailsSummary,
  DetailsContent,
} from "@tiptap/extension-details";
import Image from "@tiptap/extension-image";
import { TextStyle, Color } from "@tiptap/extension-text-style";
import Highlight from "@tiptap/extension-highlight";
import CodeBlockLowlight from "@tiptap/extension-code-block-lowlight";
import { createLowlight, common } from "lowlight";
import { Plugin } from "@tiptap/pm/state";
import { blockId } from "./document";
const nodeTypes = [
  "paragraph",
  "heading",
  "codeBlock",
  "bulletList",
  "orderedList",
  "listItem",
  "blockquote",
  "hardBreak",
  "horizontalRule",
  "table",
  "tableRow",
  "tableCell",
  "tableHeader",
  "details",
  "detailsSummary",
  "detailsContent",
  "image",
  "definition",
  "example",
  "comparison",
  "formula",
  "commonMistake",
  "question",
];
const IDs = Extension.create({
  name: "notebookIds",
  addGlobalAttributes() {
    return [
      {
        types: nodeTypes,
        attributes: {
          block_id: {
            default: null,
            parseHTML: () => null,
            renderHTML: () => ({}),
          },
        },
      },
    ];
  },
  addProseMirrorPlugins() {
    return [
      new Plugin({
        appendTransaction(_transactions, _old, state) {
          const seen = new Set<string>();
          let tr = state.tr,
            changed = false;
          state.doc.descendants((node, pos) => {
            if (node.isText || !nodeTypes.includes(node.type.name)) return;
            let id = node.attrs.block_id;
            if (!id || seen.has(id)) {
              id = blockId();
              tr = tr.setNodeMarkup(pos, undefined, {
                ...node.attrs,
                block_id: id,
              });
              changed = true;
            }
            seen.add(id);
          });
          return changed ? tr : null;
        },
      }),
    ];
  },
});
const NotebookColor = Color.extend({
  addGlobalAttributes() {
    return [
      {
        types: ["textStyle"],
        attributes: {
          color: {
            default: null,
            parseHTML: (element: HTMLElement) => element.getAttribute("data-nb-color"),
            renderHTML: (attributes: {color?:string}) =>
              attributes.color
                ? {
                    "data-nb-color": attributes.color,
                    class: `nb-ink-${attributes.color}`,
                  }
                : {},
          },
        },
      },
    ];
  },
});
const studyNodes = [
  "definition",
  "example",
  "comparison",
  "formula",
  "commonMistake",
  "question",
].map((name) =>
  Node.create({
    name,
    group: "block",
    content: "block+",
    defining: true,
    addAttributes() {
      return {
        title: {
          default:
            name === "commonMistake"
              ? "Common mistake"
              : name[0].toUpperCase() + name.slice(1),
        },
      };
    },
    parseHTML() {
      return [{ tag: `aside[data-study="${name}"]` }];
    },
    renderHTML({ HTMLAttributes }) {
      return [
        "aside",
        mergeAttributes(HTMLAttributes, {
          "data-study": name,
          class: "nb-study-block",
        }),
        [
          "p",
          { class: "nb-study-label", contenteditable: "false" },
          HTMLAttributes.title,
        ],
        ["div", {}, 0],
      ];
    },
  }),
);
export const notebookExtensions = () => [
  StarterKit.configure({
    heading: { levels: [1, 2, 3] },
    codeBlock: false,
    link: { openOnClick: false },
  }),
  TableKit,
  Details.configure({ persist: true }),
  DetailsSummary,
  DetailsContent,
  Image.configure({ allowBase64: true }),
  TextStyle,
  NotebookColor,
  Highlight.configure({ multicolor: true }),
  CodeBlockLowlight.configure({ lowlight: createLowlight(common) }),
  IDs,
  ...studyNodes,
];
