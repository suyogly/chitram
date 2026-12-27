// Small wrappers around Base UI (@base-ui/react). Base UI is headless, so these
// keep the existing class names and the cream paper look; the CSS in app.css
// gives them the rounded corners.
import { Button as BaseButton } from "@base-ui/react/button";
import { Input as BaseInput } from "@base-ui/react/input";
import { Slider } from "@base-ui/react/slider";
import { Switch as BaseSwitch } from "@base-ui/react/switch";
import { Toggle } from "@base-ui/react/toggle";
import { ToggleGroup } from "@base-ui/react/toggle-group";
import { Tooltip } from "@base-ui/react/tooltip";
import { Select } from "@base-ui/react/select";
import { Progress } from "@base-ui/react/progress";
import { ScrollArea } from "@base-ui/react/scroll-area";
import type { ButtonHTMLAttributes, CSSProperties, InputHTMLAttributes, ReactElement, ReactNode, Ref } from "react";

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & { ref?: Ref<HTMLButtonElement> };

export function Button(props: ButtonProps) {
  const { type = "button", ...rest } = props;
  return <BaseButton type={type} {...rest} />;
}

type InputProps = InputHTMLAttributes<HTMLInputElement> & { ref?: Ref<HTMLInputElement> };

export function Input(props: InputProps) {
  return <BaseInput {...(props as object)} />;
}

export function Tip(props: { label: string; children: ReactElement }) {
  return (
    <Tooltip.Root>
      <Tooltip.Trigger delay={350} render={props.children} />
      <Tooltip.Portal>
        <Tooltip.Positioner sideOffset={6} className="tip-positioner">
          <Tooltip.Popup className="tip">{props.label}</Tooltip.Popup>
        </Tooltip.Positioner>
      </Tooltip.Portal>
    </Tooltip.Root>
  );
}

export function Range(props: {
  label: string;
  min: number;
  max: number;
  step?: number;
  value: number;
  onChange: (value: number) => void;
}) {
  return (
    <Slider.Root
      className="range"
      min={props.min}
      max={props.max}
      step={props.step ?? 1}
      value={props.value}
      onValueChange={(v) => props.onChange(Array.isArray(v) ? v[0] : (v as number))}
    >
      <Slider.Control className="range-control">
        <Slider.Track className="range-track">
          <Slider.Indicator className="range-indicator" />
          <Slider.Thumb className="range-thumb" aria-label={props.label} />
        </Slider.Track>
      </Slider.Control>
    </Slider.Root>
  );
}

export function Switch(props: { checked: boolean; label: string; onChange: (checked: boolean) => void }) {
  return (
    <BaseSwitch.Root className="switch" checked={props.checked} onCheckedChange={props.onChange} aria-label={props.label}>
      <BaseSwitch.Thumb className="switch-thumb" />
    </BaseSwitch.Root>
  );
}

// Single-choice group. Pressing the chosen option again keeps it chosen, like
// the old buttons did.
export function Choice<T extends string>(props: {
  className: string;
  value: T;
  options: ReadonlyArray<{ value: T; label: ReactNode; className?: string; title?: string; ariaLabel?: string }>;
  onChange: (value: T) => void;
  ariaLabel?: string;
}) {
  return (
    <ToggleGroup
      className={props.className}
      aria-label={props.ariaLabel}
      value={[props.value]}
      onValueChange={(next) => {
        const picked = (next as T[]).find((v) => v !== props.value);
        if (picked !== undefined) props.onChange(picked);
      }}
    >
      {props.options.map((o) => (
        <Toggle key={o.value} value={o.value} className={o.className} title={o.title} aria-label={o.ariaLabel}>
          {o.label}
        </Toggle>
      ))}
    </ToggleGroup>
  );
}

export function FontSelect(props: { value: string; options: string[]; label: string; onChange: (value: string) => void }) {
  const options = props.options.includes(props.value) || !props.value ? props.options : [props.value, ...props.options];
  return (
    <Select.Root value={props.value} onValueChange={(v) => { if (typeof v === "string") props.onChange(v); }}>
      <Select.Trigger className="select-trigger" aria-label={props.label}>
        <Select.Value />
        <Select.Icon className="select-icon"><span className="ms sm">expand_more</span></Select.Icon>
      </Select.Trigger>
      <Select.Portal>
        <Select.Positioner sideOffset={6} alignItemWithTrigger={false} className="select-positioner">
          <Select.Popup className="select-popup">
            <Select.List>
              {options.map((o) => (
                <Select.Item key={o} value={o} className="select-item">
                  <Select.ItemText>{o}</Select.ItemText>
                  <Select.ItemIndicator className="select-check"><span className="ms sm">check</span></Select.ItemIndicator>
                </Select.Item>
              ))}
            </Select.List>
          </Select.Popup>
        </Select.Positioner>
      </Select.Portal>
    </Select.Root>
  );
}

export function StepProgress(props: { label: string }) {
  return (
    <Progress.Root className="status-banner progress" value={null} aria-label={props.label}>
      <Progress.Label className="progress-label">{props.label}</Progress.Label>
      <Progress.Track className="progress-track"><Progress.Indicator className="progress-indicator" /></Progress.Track>
    </Progress.Root>
  );
}

export function Scroll(props: { className: string; children: ReactNode; style?: CSSProperties }) {
  return (
    <ScrollArea.Root className={props.className + " scroll-root"} style={props.style}>
      <ScrollArea.Viewport className="scroll-viewport">{props.children}</ScrollArea.Viewport>
      <ScrollArea.Scrollbar className="scroll-bar" orientation="vertical">
        <ScrollArea.Thumb className="scroll-thumb" />
      </ScrollArea.Scrollbar>
    </ScrollArea.Root>
  );
}
