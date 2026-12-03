export function Steps({ active }: { active: number }) {
  return (
    <nav aria-label="Import steps" className="panel panel-pad">
      <ol className="steps">
        {["Setup", "Upload", "Map and validate", "Confirm and run"].map(
          (step, index) => (
            <li
              key={step}
              aria-current={index + 1 === active ? "step" : undefined}
            >
              <span>{index + 1}</span>
              {step}
            </li>
          ),
        )}
      </ol>
    </nav>
  );
}
