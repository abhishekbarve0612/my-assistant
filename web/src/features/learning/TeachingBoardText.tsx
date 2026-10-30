import type { TeachingBoardData } from "../../api/teachingBoards";

export function TeachingBoardText({ board }: { board: TeachingBoardData }) {
  const label = (id: string) => board.nodes.find(node => node.id === id)?.label ?? id;
  return <section aria-label="Drawing as text"><h4>Drawing as text</h4>
    <ol>{board.steps.slice(0, board.step + 1).map((step, index) => <li key={index}>{step.caption}</li>)}</ol>
    <ul>{board.nodes.map(node => <li key={node.id}>{node.label}{board.marks.labels[node.id] ? ` · My label: ${board.marks.labels[node.id]}` : ""}</li>)}
      {board.edges.map(edge => <li key={edge.id}>{label(edge.from_id)} → {label(edge.to_id)}{edge.label ? `: ${edge.label}` : ""}</li>)}
      {board.marks.connections.map((edge, index) => <li key={`mine-${index}`}>My connection: {label(edge.from_id)} → {label(edge.to_id)}</li>)}
    </ul>
  </section>;
}
