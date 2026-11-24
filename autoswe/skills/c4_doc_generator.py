"""C4 Architecture Model & Mermaid Diagram Synthesis Skill."""
from typing import Dict, Any, List

class C4DocGenerator:
    """Software Engineering Skill: Architecture Documentation & C4 Diagram Generator."""

    @classmethod
    def generate_c4_mermaid(cls, system_name: str, containers: List[Dict[str, str]]) -> str:
        diagram_lines = [
            "flowchart TD",
            f'    User["Client / AI Agent"] --> Gateway["API Gateway / Entrypoint"]',
            f'    subgraph {system_name} ["System: {system_name}"]'
        ]

        for c in containers:
            c_id = c.get("id", "Container")
            c_name = c.get("name", "Service")
            c_desc = c.get("desc", "Component")
            diagram_lines.append(f'        {c_id}["{c_name}<br/><small>{c_desc}</small>"]')

        diagram_lines.append('    end')
        diagram_lines.append('    Gateway --> ' + containers[0].get("id", "Container"))
        
        return "\n".join(diagram_lines)
