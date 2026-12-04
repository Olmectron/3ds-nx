#version 450
layout(location = 0) in vec2 vUv;
layout(location = 0) out vec4 FragColor;
layout(binding = 0) uniform sampler2D uTex;
layout(std140, binding = 2) uniform Present { ivec4 uP; int uS; };  // out_w, out_h, flip, screen width (out_h); the image's scale
void main() {
    float fx = vUv.x * float(uP.w), fy = vUv.y * float(uP.x);  // the screen's pixel, in fractions
    float col = float(uP.x) - fy;
    float y = uP.z != 0 ? float(uP.y) - fx : fx;
    float row = float(uP.y) - y;
    ivec2 t = clamp(ivec2(vec2(col, row) * float(uS)), ivec2(0), ivec2(uP.x, uP.y) * uS - 1);
    FragColor = vec4(texelFetch(uTex, t, 0).rgb, 1.0);
}
