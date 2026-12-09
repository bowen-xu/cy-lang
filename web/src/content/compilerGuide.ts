import type {
  CompilerFlowExample,
  CompilerFlowNode,
  CompilerGuide,
  SourceReference
} from '@/types/compilerGuide';

const pinnedCommit = '118ed3e1878d97ea4357a3f371e3cdd9dfc32b57';

const nodeDescriptions: Record<string, string> = {
  'source-input': '接收源文件和所有会影响编译结果的选项，建立本次编译请求的入口契约。',
  'normalize-cache': '补齐默认协作者、规范化路径与模式，并生成能够唯一标识最终 LLVM IR 的缓存键。',
  'cache-decision': '用完整缓存键查询已编译结果；命中时直接返回，未命中时进入完整编译流水线。',
  'cache-hit-return': '返回此前在相同源码和编译配置下生成并验证过的 LLVM IR。',
  'semantic-hir': '把源码加载为已经完成名称绑定、类型推断和常量求值的 semantic HIR。',
  'post-inference': '再次扫描调用点并重建 HIR 语义；正常主线的具体函数通常已在第一轮生成并推断。',
  'typeflow-gate': '按配置审计或应用 TypeFlow 返回类型结论；默认关闭，不替代 HIR 类型系统。',
  'mir-lowering': '把稳定的 HIR 语义转换为显式控制流、所有权、cleanup 和异常边的 MIR。',
  'llvm-codegen': '消费 MIR 与声明上下文，按照 ABI 约束生成可交给 LLVM 的原始 IR。',
  'optimize-validate': '运行目标优化，并检查最终 IR 中不允许残留的 primitive call、invoke 或声明。',
  'cache-commit': '只有所有阶段成功后才把最终 IR 写入共享缓存并返回给调用方。',
  defaults: '为未显式传入的 profiler、共享缓存和 import 搜索路径补齐无副作用的默认对象。',
  'normalize-path': '把文件路径和 TypeFlow 模式转换为稳定表示，避免等价输入产生不同缓存身份。',
  'build-key': '汇总源码摘要与所有影响 IR 的配置，构造最终 LLVM 产物的缓存身份。',
  'lookup-key': '在共享 compiled 映射中查找最终 IR，并决定提前返回还是继续编译。',
  'build-hir': '解析源码得到 CST，再构造只表达语法结构、尚未完成语义解析的初始 HIR。',
  'build-read-source': '读取源文件并确定稳定模块名，为 parser 与 HIR provenance 建立共同输入。',
  'build-parse-cst': '调用 ANTLR parser，把源码转换为保留语法结构的 CST。',
  'build-visit-cst': 'HirBuilder 按语法规则访问 CST，构造声明、语句、表达式与尚未解析的类型节点。',
  'build-normalize-module': '按源码顺序分类 import、声明和顶层语句，并把顶层可执行语句收进 synthetic main。',
  'inject-runtime': '把 builtins、模块名和 lambda 辅助声明加入入口环境，使后续名称查找能够访问它们。',
  'runtime-tag-origin': '在插入外部声明前记录当前模块声明的 provenance 与稳定顺序。',
  'runtime-prepare-builtins': '按需预编译 builtin 模块并缓存已经完成名称绑定和类型推断的声明。',
  'runtime-inject-builtins': '深复制允许隐式可见的 builtin 声明，避免不同模块共享可变 HIR 状态。',
  'runtime-inject-entry': '注入 __name__ 全局变量，并把 builder 收集的 lambda 辅助函数加入模块。',
  'runtime-predeclare-signatures': '在递归 import 前建立签名级作用域与 overload 元数据，使循环引用可查找。',
  imports: '先建立可递归引用的声明表，再沿 import 图加载各模块并共享同一编译缓存。',
  'imports-cache-loading': '先把半成品模块写入共享 HIR 缓存并标记正在加载，供循环 import 复用和检测。',
  'imports-find-module': '按 import 名在搜索路径与 builtins 目录中定位实际 Cy 源文件。',
  'imports-load-recursively': '以非入口模块模式递归调用 semantic loader，并共享缓存、搜索路径与 profiler。',
  'imports-select-bindings': '根据 namespace、from-import 与 overload import 语义筛选公开模块和名称。',
  'imports-attach-results': '把解析结果写回 import metadata，并把 namespace 模块插入当前模块。',
  'resolve-names': '把每个名称引用绑定到唯一 HIR 定义，处理作用域、导入和遮蔽；resolved_def 供后续类型推断直接消费。',
  'names-prepare-module-scope': '建立 global/module scope，并索引当前模块可见的 class、protocol 与 overload metadata。',
  'names-declare-top-level': '按源码顺序把 import、函数、类型和变量注册到模块作用域，保留覆盖与追加规则。',
  'names-enter-declarations': '为函数与类建立嵌套作用域，注册参数、成员和类型注解，再进入声明体。',
  'names-resolve-expressions': '递归访问语句和表达式，通过 scope lookup 把名称引用写入 resolved_def。',
  'names-complete-bodies': '完成函数捕获和类成员绑定，恢复外层作用域并返回 resolved HIR。',
  'infer-types': '根据已绑定定义传播类型约束并选择 overload，产生 resolved_type 与 resolved_func。',
  'infer-session-reset': '清空上一模块遗留的推断状态，同时复用已装配好的语义协作者，再进入模块级推断编排。',
  'infer-module-bindings': '扫描模块声明，建立 class、type alias、protocol、grounding 与模块已赋值名称索引。',
  'infer-declaration-prepass': '先标记模块变量并解析类型别名，保证正式声明推断看到完整、稳定的模块环境。',
  'infer-declaration-dispatch': '按声明种类把函数、类、协议和变量交给唯一的推断职责，类型别名不在此重复处理。',
  'infer-function-flow': '为每个函数建立独立的返回值、赋值状态和泛型上下文，逐语句推断后恢复外层状态。',
  'infer-expression-types': '按表达式树自底向上推断子表达式，检查 definite assignment，并把结果写入 resolved_type。',
  'infer-overload-call': '从绑定作用域取得 overload 集，按实参类型选定函数，补齐参数转换并写入 resolved_func。',
  'infer-protocol-checks': '在声明类型稳定后验证显式 protocol 实现，并缓存运行期协议类信息。',
  'infer-specializations': '分析调用过程中生成的泛型具体函数，并按稳定顺序补入模块声明。',
  'const-eval': '在名称和类型稳定后求值编译期常量，并检查全局初始化循环与依赖元数据。',
  'const-walk-declarations': '遍历模块、类、函数和嵌套控制流中的 const 声明。',
  'const-evaluate-expression': '只对受支持的编译期表达式递归求值，并复用已解析常量引用的缓存。',
  'const-store-values': '把求值结果写回 const_value，并用 has_const_value 标记缓存有效。',
  'const-check-init-cycles': '拒绝全局初始化表达式读取仍处于 loading 状态的 import 模块。',
  'const-attach-dependencies': '从已解析调用和类型引用补齐后端需要的间接 import 声明。',
  monomorphize: '再次扫描已经解析的调用点，兼容性地补齐尚未进入模块的具体函数版本。',
  reresolve: '为新生成或改写的 HIR 重新绑定名称，使其中的引用获得稳定的 resolved_def。',
  reinfer: '重新推断新版本里的表达式类型与调用目标，补齐 MIR lowering 所需的语义信息。',
  'gate-mode': '检查 TypeFlow gate 是否关闭；关闭时完全跳过 bridge 初始化和分析。',
  'run-gate': '在 audit、enforce 或 apply 模式下运行跨模块返回类型分析，并按模式处理结论。',
  'record-gate': '把 TypeFlow 的报告数、违规数和实际写回数记录到 profiler 事件。',
  'create-lowerer': '根据 import 外部化策略构造本轮 MIR lowerer，并初始化模块级 lowering 状态。',
  'lower-module': '进入 MIR 模块编排器，建立函数、全局状态和模块级控制流骨架。',
  'lower-functions': '逐函数把 HIR block、statement 和 expression 转换为 MIR 指令与控制流图。',
  'lower-cleanup': '把值所有权、析构顺序、异常 cleanup 和 zero-cost EH 边显式编码进 MIR。',
  'declaration-context': '从 semantic HIR 提取 MIR 尚未承载的 class、protocol、reflection 与 ABI 声明面。',
  'create-codegen': '用 MIR、IR backend 和声明上下文构造共享同一 LLVM context 的 codegen。',
  'emit-declarations': '先生成类型布局、全局变量和函数声明，为后续函数体中的引用建立 LLVM symbol。',
  'emit-bodies': '逐个分派非 external MIR 函数的指令，生成对应 LLVM basic block 与指令。',
  'emit-abi': '补齐 vref、type object 等 ABI 索引和 EH personality，输出完整的 raw LLVM IR。',
  'optimize-ir': '按指定优化等级运行 LLVM pass pipeline，得到供最终检查和执行使用的 IR。',
  'residual-check': '验证架构承诺：应内联的 primitive 以及禁止的 invoke 或声明不能残留。',
  'store-cache': '以完整缓存键提交已经验证的最终 IR，失败或半成品不会进入共享缓存。',
  'return-ir': '把最终 LLVM IR 文本作为 compile_file 的唯一成功结果返回。'
};

function source(
  id: string,
  label: string,
  path: string,
  startLine: number,
  endLine: number,
  note: string
): SourceReference {
  return { id, label, commit: pinnedCommit, path, startLine, endLine, note };
}

function node(
  value: Omit<CompilerFlowNode, 'code' | 'description'> & {
    code?: string;
    description?: string;
  }
): CompilerFlowNode {
  return {
    ...value,
    code: value.code ?? value.id,
    description: value.description ?? nodeDescriptions[value.id] ?? ''
  };
}

const semanticExampleSource = `import math

LIMIT: const[int64] = 20 + 22

def main() -> int64:
    result = math.add(LIMIT, 1)
    print(result)
    return result`;

function semanticExample(
  before: string,
  after: string,
  explanation: string
): CompilerFlowExample {
  return {
    source: semanticExampleSource,
    before,
    after,
    explanation
  };
}

const compileContract = source('compile-contract', 'compile_file 入口', 'cyc/compiler.py', 100, 136, '顶层编译入口及错误边界。');
const cacheStage = source('cache-stage', '配置与缓存', 'cyc/compiler.py', 137, 163, '默认协作者、路径、模式和缓存键。');
const semanticCall = source('semantic-call', '加载 semantic HIR', 'cyc/compiler.py', 165, 199, '顶层调用 semantic loader。');
const semanticLoader = source('semantic-loader', 'semantic loader 内部顺序', 'cyc/hir/modules.py', 252, 348, 'HIR 构建、import、名称绑定、类型推断和常量求值。');
const postInference = source('post-inference', '后置 HIR 语义收尾', 'cyc/compiler.py', 250, 279, '再次扫描调用点，然后统一重建名称和类型信息。');
const resolveInfer = source('resolve-infer', '名称绑定与类型推断', 'cyc/compiler.py', 292, 313, '固定 resolve → infer 顺序。');
const typeflowGate = source('typeflow-gate', 'TypeFlow return gate', 'cyc/compiler.py', 347, 399, '关闭、审计、强制和应用模式。');
const mirBoundary = source('mir-boundary', 'MIR lowering 边界', 'cyc/compiler.py', 201, 214, '构造 MirLowerer 并 lower module。');
const mirEntry = source('mir-entry', 'MirLowerer 模块入口', 'cyc/mir/lower.py', 2600, 2611, '模块 lowering 的编排入口。');
const codegenBoundary = source('codegen-boundary', 'LLVM codegen 边界', 'cyc/compiler.py', 216, 234, '声明上下文、codegen 和 raw IR。');
const codegenOrder = source('codegen-order', 'LLVM module 生成顺序', 'cyc/codegen/module_orchestration.py', 31, 47, '声明、函数体与 ABI 索引。');
const llvmOutput = source('llvm-output', 'LLVM IR 文本出口', 'cyc/codegen/llvm_gen.py', 414, 417, '完成 module 和 EH personality。');
const optimizeCommit = source('optimize-commit', '优化、检查与缓存提交', 'cyc/compiler.py', 236, 247, '最终 IR 的 commit point。');
const rawHirBuild = source('raw-hir-build', '源码、CST 与 HIR 入口', 'cyc/hir/modules.py', 373, 412, '读取源码、调用 parser 并进入 HirBuilder。');
const hirModuleAssembly = source('hir-module-assembly', 'HIR 模块组装', 'cyc/hir/builder.py', 205, 256, '分类顶层节点并按需合成 main。');
const builtinCompilation = source('builtin-compilation', 'builtin 准备与注入', 'cyc/hir/modules.py', 133, 180, '按需编译 builtin 并进入声明注入。');
const runtimeSetup = source('runtime-setup', '入口环境设置', 'cyc/hir/module_load_setup.py', 38, 127, '复制 builtin、注入入口声明并预声明签名作用域。');
const importLoadEntry = source('import-load-entry', 'import 加载入口', 'cyc/hir/modules.py', 279, 293, '预声明后缓存半成品模块并开始 import 解析。');
const moduleLookup = source('module-lookup', '模块文件查找', 'cyc/hir/modules.py', 355, 369, '在搜索路径与 builtins 目录定位模块文件。');
const importResolution = source('import-resolution', '递归 import 解析', 'cyc/hir/modules.py', 424, 487, '递归加载、筛选导入并写回模块。');
const nameResolutionEntry = source('name-resolution-entry', 'NameResolver 主流程', 'cyc/hir/semantic_analysis/name_resolution.py', 102, 149, '建立模块作用域，分两遍声明和解析声明体。');
const topLevelBindings = source('top-level-bindings', '顶层名称绑定', 'cyc/hir/semantic_analysis/name_resolution_bindings.py', 49, 108, '把 import、overload 和声明注册到模块作用域。');
const declarationBodyResolution = source('declaration-body-resolution', '声明体与嵌套作用域', 'cyc/hir/semantic_analysis/name_resolution_declaration_bodies.py', 37, 124, '为函数和类建立作用域并解析其内部。');
const expressionNameResolution = source('expression-name-resolution', '表达式名称绑定', 'cyc/hir/semantic_analysis/name_resolution_exprs.py', 77, 128, '递归表达式并写入 resolved_def。');
const constantEvaluation = source('constant-evaluation', '常量求值遍历', 'cyc/hir/const_eval.py', 127, 193, '遍历声明与控制流并缓存常量值。');
const initializationCycleCheck = source('initialization-cycle-check', '全局初始化循环检查', 'cyc/hir/module_load_post_analysis.py', 58, 71, '拒绝读取仍在加载模块的全局初始化。');
const importedDependencyClosure = source('imported-dependency-closure', '间接 import 依赖闭包', 'cyc/hir/module_dependencies.py', 48, 104, '补齐后端需要的已解析类和函数依赖。');
const typeInferenceEntry = source('type-inference-entry', 'TypeInferrer 入口', 'cyc/hir/semantic_analysis/type_inference.py', 280, 290, '重置推断 session 并进入模块编排。');
const firstPassCallSpecialization = source('first-pass-call-specialization', '第一轮生成并推断具体函数', 'cyc/hir/semantic_analysis/call_target_resolution.py', 370, 425, '调用点立即处理变参、泛型与其他需要具体化的函数。');
const typeInferenceSession = source('type-inference-session', '语义推断 session', 'cyc/hir/semantic_analysis/type_inference_session.py', 211, 252, '集中拥有推断状态与模块、声明编排器。');
const moduleInferenceOrder = source('module-inference-order', '模块推断顺序', 'cyc/hir/semantic_analysis/module_inference.py', 79, 93, '绑定、声明、协议缓存与泛型具体版本的稳定处理顺序。');
const moduleInferenceBindings = source('module-inference-bindings', '模块绑定与预处理', 'cyc/hir/semantic_analysis/module_inference.py', 96, 125, '收集模块索引并在正式推断前处理变量和类型别名。');
const declarationDispatch = source('declaration-dispatch', '声明推断分派', 'cyc/hir/semantic_analysis/type_inference_declarations.py', 44, 68, '声明种类到唯一推断职责的分派。');
const functionInferenceFlow = source('function-inference-flow', '函数上下文与语句遍历', 'cyc/hir/semantic_analysis/function_context.py', 105, 169, '建立函数局部状态、遍历语句并恢复外层上下文。');
const statementInferenceDispatch = source('statement-inference-dispatch', '语句推断分派', 'cyc/hir/semantic_analysis/statements.py', 62, 94, '按 HIR statement 种类进入控制流与表达式推断。');
const expressionInferenceDispatch = source('expression-inference-dispatch', '表达式自底向上推断', 'cyc/hir/semantic_analysis/expressions.py', 77, 130, '先推断子表达式并写入 resolved_type。');
const overloadResolution = source('overload-resolution', '调用 overload 决议', 'cyc/hir/semantic_analysis/calls.py', 55, 72, '从作用域候选集中按实参类型选择函数。');
const resolvedCallMetadata = source('resolved-call-metadata', '调用结果写回', 'cyc/hir/semantic_analysis/calls.py', 88, 123, '记录 resolved_func、返回类型并完成参数转换。');
const specializationCompletion = source('specialization-completion', '协议检查与泛型版本补全', 'cyc/hir/semantic_analysis/module_inference.py', 113, 149, '验证协议实现，并分析、追加新生成的泛型具体函数。');

const normalizeInternal = [
  node({ id: 'defaults', title: '补齐 profiler / cache / search paths', kind: 'process', inputs: ['用户配置'], outputs: ['完整配置'], pseudocode: 'profiler ??= null_profiler\ncompiled ??= {}\nsearch_paths ??= []', sources: [cacheStage] }),
  node({ id: 'normalize-path', title: '规范化路径与模式', kind: 'process', inputs: ['filepath', 'gate mode'], outputs: ['absolute path', 'normalized mode'], pseudocode: 'path = abspath(filepath)\nmode = normalize_typeflow_mode(mode)', sources: [cacheStage] }),
  node({ id: 'build-key', title: '构造 LLVM cache key', kind: 'process', inputs: ['源码摘要', '所有 IR 配置'], outputs: ['cache key'], pseudocode: 'key = ("llvm", path, source_hash, entry_mode,\n       import_policy, opt_level, typeflow, backend)', sources: [cacheStage] }),
  node({ id: 'lookup-key', title: '查询缓存', kind: 'decision', inputs: ['cache key'], outputs: ['命中 IR', '未命中'], pseudocode: 'if key in compiled:\n  return compiled[key]\ncontinue compilation', sources: [cacheStage] })
];

const hirBuildInternal = [
  node({ id: 'build-read-source', title: '读取源码并确定模块名', kind: 'start', inputs: ['filepath'], outputs: ['source', 'module name'], pseudocode: 'source = read(filepath)\nmodule_name = requested_name ?? stem(filepath)', sources: [rawHirBuild] }),
  node({ id: 'build-parse-cst', title: '解析为 ANTLR CST', kind: 'process', inputs: ['source'], outputs: ['CST'], pseudocode: 'cst = parse(source)', sources: [rawHirBuild] }),
  node({ id: 'build-visit-cst', title: '访问语法节点并构造 HIR', kind: 'process', inputs: ['CST'], outputs: ['HIR nodes'], pseudocode: 'builder = HirBuilder(module_name)\nnode = builder.visit(cst)', sources: [rawHirBuild, hirModuleAssembly] }),
  node({ id: 'build-normalize-module', title: '组装声明并合成入口函数', kind: 'terminal', inputs: ['top-level HIR nodes'], outputs: ['syntactic HirModule'], pseudocode: 'separate(imports, declarations, statements)\nif top_level_statements:\n  append(synthetic_main(top_level_statements))', sources: [hirModuleAssembly] })
];

const runtimeInjectionInternal = [
  node({ id: 'runtime-tag-origin', title: '记录声明来源与顺序', kind: 'start', inputs: ['syntactic HirModule'], outputs: ['provenance-tagged HIR'], pseudocode: 'for declaration in module.body:\n  tag_origin_module_and_order(declaration)', sources: [runtimeSetup] }),
  node({ id: 'runtime-prepare-builtins', title: '按需编译 builtin 声明', kind: 'process', inputs: ['builtin sources'], outputs: ['BUILTINS_HIR cache'], pseudocode: 'if builtin_cache is empty:\n  parse_resolve_and_infer_builtin_modules()', sources: [builtinCompilation] }),
  node({ id: 'runtime-inject-builtins', title: '复制并注入隐式 builtin', kind: 'process', inputs: ['HIR', 'BUILTINS_HIR'], outputs: ['HIR + builtin declarations'], pseudocode: 'for visible_builtin in builtins:\n  prepend(deepcopy(visible_builtin))', sources: [builtinCompilation, runtimeSetup] }),
  node({ id: 'runtime-inject-entry', title: '注入 __name__ 与 lambda helpers', kind: 'process', inputs: ['HIR', 'builder helpers'], outputs: ['entry-ready HIR'], pseudocode: 'append(global___name__)\nappend(builder.lambda_functions)', sources: [runtimeSetup] }),
  node({ id: 'runtime-predeclare-signatures', title: '预声明签名级作用域', kind: 'terminal', inputs: ['entry-ready HIR'], outputs: ['signature scope', 'overload metadata'], pseudocode: 'prepare_overload_metadata(module)\ndefine_module_signatures(module.scope)', sources: [runtimeSetup] })
];

const importInternal = [
  node({ id: 'imports-cache-loading', title: '缓存半成品并标记 loading', kind: 'start', inputs: ['predeclared HIR', 'cache key'], outputs: ['shared loading module'], pseudocode: 'compiled[cache_key] = module\nmodule.is_loading = true', sources: [importLoadEntry] }),
  node({ id: 'imports-find-module', title: '定位 import 源文件', kind: 'process', inputs: ['import name', 'search paths'], outputs: ['module filepath'], pseudocode: 'module_file = find_module(import.name, search_paths)', sources: [moduleLookup, importResolution] }),
  node({ id: 'imports-load-recursively', title: '递归加载 imported module', kind: 'process', inputs: ['module filepath', 'shared cache'], outputs: ['semantic imported module'], pseudocode: 'imported = load_semantic_hir(\n  module_file, compiled=compiled, entry=false\n)', sources: [importResolution] }),
  node({ id: 'imports-select-bindings', title: '筛选 namespace 与导入名称', kind: 'process', inputs: ['imported module', 'import form'], outputs: ['resolved modules', 'resolved names'], pseudocode: 'modules, names = select_imports(imported, import_node)\nwrite_import_metadata(modules, names)', sources: [importResolution] }),
  node({ id: 'imports-attach-results', title: '挂回依赖并插入模块声明', kind: 'terminal', inputs: ['resolved imports'], outputs: ['module graph'], pseudocode: 'module.resolved_import_modules = imports\ninsert_imported_modules(module, namespace_modules)', sources: [importResolution] })
];

const nameResolutionInternal = [
  node({ id: 'names-prepare-module-scope', title: '建立模块作用域与语义索引', kind: 'start', inputs: ['module graph'], outputs: ['module scope', 'class/protocol index'], pseudocode: 'prepare_overload_metadata(module)\nmodule.scope = Scope(parent=global_scope)\nindex_classes_and_protocols()', sources: [nameResolutionEntry] }),
  node({ id: 'names-declare-top-level', title: '按源码顺序声明顶层名称', kind: 'process', inputs: ['module body', 'module scope'], outputs: ['visible top-level bindings'], pseudocode: 'for declaration in module.body:\n  declare_import_function_type_or_variable(declaration)', sources: [nameResolutionEntry, topLevelBindings] }),
  node({ id: 'names-enter-declarations', title: '建立函数与类的嵌套作用域', kind: 'process', inputs: ['top-level bindings'], outputs: ['function/class scopes'], pseudocode: 'for declaration in module:\n  enter_scope(declaration)\n  register_parameters_members_and_types()', sources: [declarationBodyResolution] }),
  node({ id: 'names-resolve-expressions', title: '递归绑定语句与表达式名称', kind: 'process', inputs: ['HIR bodies', 'scope chain'], outputs: ['resolved_def'], pseudocode: 'for expression in declaration_bodies:\n  expression.scope = current_scope\n  expression.resolved_def = scope.lookup(name)', sources: [expressionNameResolution] }),
  node({ id: 'names-complete-bodies', title: '收集捕获并恢复外层作用域', kind: 'terminal', inputs: ['resolved declaration bodies'], outputs: ['resolved HIR module'], pseudocode: 'collect_function_captures()\nrestore_parent_scope()\nreturn module', sources: [declarationBodyResolution, nameResolutionEntry] })
];

const constEvaluationInternal = [
  node({ id: 'const-walk-declarations', title: '遍历模块与嵌套声明', kind: 'start', inputs: ['typed HIR module'], outputs: ['const declarations'], pseudocode: 'for declaration in module:\n  visit_const_declarations_recursively(declaration)', sources: [constantEvaluation] }),
  node({ id: 'const-evaluate-expression', title: '求值编译期表达式', kind: 'process', inputs: ['const initializer', 'resolved_def'], outputs: ['constant value'], pseudocode: 'value = eval_const_expr(initializer)\nreuse_cached_const_references()', sources: [constantEvaluation] }),
  node({ id: 'const-store-values', title: '写入常量缓存', kind: 'process', inputs: ['constant value'], outputs: ['const_value', 'has_const_value'], pseudocode: 'declaration.const_value = value\ndeclaration.has_const_value = true', sources: [constantEvaluation] }),
  node({ id: 'const-check-init-cycles', title: '检查全局初始化循环', kind: 'decision', inputs: ['global initializers', 'loading modules'], outputs: ['通过', 'ModuleLoadError'], pseudocode: 'for module_ref in loading_module_refs(initializer):\n  raise initialization_cycle_error', sources: [initializationCycleCheck] }),
  node({ id: 'const-attach-dependencies', title: '补齐间接 import 依赖', kind: 'terminal', inputs: ['resolved calls and types'], outputs: ['semantic HIR module'], pseudocode: 'repeat:\n  append_missing_class_and_function_dependencies()\nuntil dependency_closure_is_stable', sources: [importedDependencyClosure, semanticLoader] })
];

const typeInferenceInternal = [
  node({ id: 'infer-session-reset', title: '重置推断 session', kind: 'start', inputs: ['resolved HIR module'], outputs: ['clean inference state'], pseudocode: 'session.reset(module)\nreturn module_orchestrator.run(module)', sources: [typeInferenceEntry, typeInferenceSession] }),
  node({ id: 'infer-module-bindings', title: '建立模块级类型索引', kind: 'process', inputs: ['module declarations'], outputs: ['classes', 'aliases', 'protocols', 'assigned names'], pseudocode: 'snapshot = analyze_module_bindings(module)\nconfigure_module_bindings(snapshot)', sources: [moduleInferenceOrder, moduleInferenceBindings] }),
  node({ id: 'infer-declaration-prepass', title: '预处理变量与 type alias', kind: 'process', inputs: ['module bindings'], outputs: ['stable module environment'], pseudocode: 'for declaration in module:\n  mark_module_assignment(declaration)\n  resolve_type_alias(declaration)', sources: [moduleInferenceBindings] }),
  node({ id: 'infer-declaration-dispatch', title: '分派模块声明', kind: 'process', inputs: ['stable declarations'], outputs: ['declaration inference jobs'], pseudocode: 'for declaration in module:\n  infer_function_or_class_or_protocol_or_var(declaration)', sources: [declarationDispatch] }),
  node({ id: 'infer-function-flow', title: '进入函数并遍历语句', kind: 'process', inputs: ['function declaration'], outputs: ['typed statements', 'return type'], pseudocode: 'enter_function_state(function)\nprepare_inputs(function)\nfor statement in function.body:\n  infer_statement(statement)\nrestore_outer_state()', sources: [functionInferenceFlow, statementInferenceDispatch] }),
  node({ id: 'infer-expression-types', title: '自底向上推断表达式', kind: 'process', inputs: ['HIR expression', 'flow state'], outputs: ['resolved_type'], pseudocode: 'check_definite_assignment(expression)\ninfer_children(expression)\nexpression.resolved_type = infer_result(expression)', sources: [expressionInferenceDispatch] }),
  node({ id: 'infer-overload-call', title: '选择 overload 并写回调用', kind: 'process', inputs: ['callee binding', 'argument types'], outputs: ['resolved_func', 'call resolved_type'], pseudocode: 'candidates = scope.lookup_overloads(name)\nselected = resolve_call_overload(candidates, arguments)\ncall.resolved_func = selected\ncall.resolved_type = selected.return_type', sources: [overloadResolution, resolvedCallMetadata] }),
  node({ id: 'infer-protocol-checks', title: '验证 protocol 实现', kind: 'process', inputs: ['typed classes', 'protocols'], outputs: ['verified protocol metadata'], pseudocode: 'for class in module:\n  check_explicit_protocol_impls(class)\ncache_protocol_runtime_classes()', sources: [moduleInferenceOrder, specializationCompletion] }),
  node({ id: 'infer-specializations', title: '分析并追加泛型具体函数', kind: 'terminal', inputs: ['pending monomorphized functions'], outputs: ['typed semantic HIR module'], pseudocode: 'while specialization is pending:\n  infer_function(specialization)\n  append_to_module_if_new(specialization)', sources: [specializationCompletion] })
];

const semanticInternal = [
  node({
    id: 'build-hir',
    title: 'CST → 初始 HIR',
    kind: 'process',
    inputs: ['源码'],
    outputs: ['syntactic HIR'],
    pseudocode: 'tree = parse(source)\nhir = HirBuilder().build(tree)',
    sources: [semanticLoader, rawHirBuild],
    internalNodes: hirBuildInternal,
    example: semanticExample(
      'source text\nCST: <not built>\nHIR: <not built>',
      'HirModule("main")\n  imports: [HirImport("math")]\n  declarations:\n    LIMIT: HirVarDecl(\n      type=const[int64],\n      init=HirBinOp("+", 20, 22))\n    main: HirFunction(return_type=int64, ...)\n  name refs / calls: unresolved',
      '这一阶段只把语法结构变成 HIR。LIMIT、main、调用和名称引用已经成为节点，但尚无作用域绑定、resolved_def、resolved_type 或 resolved_func。'
    )
  }),
  node({
    id: 'inject-runtime',
    title: '注入内建声明与入口环境',
    kind: 'process',
    inputs: ['syntactic HIR'],
    outputs: ['HIR + builtins'],
    pseudocode: 'inject_builtins(hir)\ninject_module_name(hir)\ninject_lambda_support(hir)',
    sources: [semanticLoader, runtimeSetup],
    internalNodes: runtimeInjectionInternal,
    example: semanticExample(
      'declarations: [LIMIT, main]\nbuiltin print: absent\n__name__: absent\nmodule scope: unset',
      'declarations:\n  [print(copy), LIMIT, main, __name__]\nprovenance:\n  origin_module_name = "main"\nmodule scope signatures:\n  {print, LIMIT, main, __name__}\noverload metadata: prepared',
      '用户没有显式声明 print 和 __name__，所以 loader 在这里注入独立 HIR 声明，并预先建立签名级作用域；原有 LIMIT 与 main 节点本身不被改写。'
    )
  }),
  node({
    id: 'imports',
    title: '预声明并递归加载 imports',
    kind: 'process',
    inputs: ['HIR', 'search paths'],
    outputs: ['module graph'],
    pseudocode: 'predeclare_signatures(hir)\nfor import in hir.imports:\n  load_semantic_hir(import)',
    sources: [semanticLoader, importResolution],
    internalNodes: importInternal,
    example: semanticExample(
      'imports:\n  HirImport("math")\n    resolved_modules = ()\ncompiled[hir_cache_key] = current module\nmodule.is_loading = true',
      'imports: []\nHirImport("math").metadata:\n  resolved_modules = [HirModule("math")]\nmodule_metadata.resolved_import_modules:\n  [HirModule("math")]\ndeclarations += [HirModule("math")]',
      'math.cy 会递归完成自己的 semantic HIR 流程。当前模块保留解析结果与模块图关系，后续名称绑定才能把表达式里的 math 指向这个 HirModule。'
    )
  }),
  node({
    id: 'resolve-names',
    title: '名称绑定',
    kind: 'process',
    inputs: ['module graph'],
    outputs: ['resolved_def'],
    pseudocode: 'NameResolver().resolve(module_graph)',
    sources: [semanticLoader, nameResolutionEntry],
    internalNodes: nameResolutionInternal,
    example: semanticExample(
      'HirNameRef("math").resolved_def = None\nHirNameRef("LIMIT").resolved_def = None\nHirNameRef("print").resolved_def = None\nHirNameRef("result").resolved_def = None',
      'math.resolved_def -> HirModule("math")\nLIMIT.resolved_def -> HirVarDecl("LIMIT")\nprint.resolved_def -> builtin HirFunction("print")\nresult target/ref -> local HirVarDecl("result")\nmain.scope -> Scope(parent=module.scope)',
      '此处回答“这个名字指向谁”，不回答“表达式是什么类型”。math.add 的具体调用目标仍要等实参类型已知后，在类型推断阶段选择。'
    ),
    qa: [
      {
        question: '名称绑定不需要类型信息吗？如果有多个 overload 怎么办？',
        answer: '决定“名称属于哪个作用域、指向哪个符号”时，不需要调用实参的类型。名称绑定会按词法作用域、import 和遮蔽规则绑定普通名称；遇到同名函数时，还会把所有声明登记在该作用域的 overload 集中，而不会在此时选出某一个函数。以 math.add(LIMIT, 1) 为例，这一步先把 math 绑定到 HirModule("math")，math 模块的作用域则保留 add 的全部 overload。声明上的类型标注此时已经存在，也可用于检查重复或不合法的声明，但不会用来推断表达式类型或决定调用目标。下一步类型推断先得到 LIMIT 和 1 的类型，再从 add 的 overload 集中按参数数量、关键字、类型可赋值性和泛型约束选择唯一候选，写入 HirCall.resolved_func 和 resolved_type；没有匹配项或结果仍有歧义时才报告类型错误。'
      }
    ]
  }),
  node({
    id: 'infer-types',
    title: '类型推断与 overload 决议',
    kind: 'process',
    inputs: ['resolved HIR'],
    outputs: ['resolved_type', 'resolved_func'],
    pseudocode: 'TypeInferrer().infer(module_graph)',
    sources: [semanticLoader, typeInferenceEntry],
    internalNodes: typeInferenceInternal,
    example: semanticExample(
      'name refs: resolved_def populated\nLIMIT initializer.resolved_type = None\nmath.add call.resolved_func = None\nmath.add call.resolved_type = None\nresult.resolved_type = None',
      '20 + 22 .resolved_type = int64\nmath.add call:\n  resolved_func -> math.add(int64, int64)\n  resolved_type = int64\nresult.resolved_type = int64\nprint call.resolved_func -> concrete print target\nmain return type = int64',
      '类型从字面量和已绑定定义向上传播。math.add 的候选集合用两个 int64 实参完成 overload 选择，调用目标和返回类型随后写回 HIR。'
    )
  }),
  node({
    id: 'const-eval',
    title: '常量求值与初始化检查',
    kind: 'process',
    inputs: ['typed HIR'],
    outputs: ['semantic HIR'],
    pseudocode: 'evaluate_constants(hir)\ncheck_global_init_cycles(hir)\nattach_import_metadata(hir)',
    sources: [semanticLoader, constantEvaluation],
    internalNodes: constEvaluationInternal,
    example: semanticExample(
      'LIMIT.is_const = true\nLIMIT.initializer.resolved_type = int64\nLIMIT.has_const_value = false\nLIMIT.const_value = <unset>\nmodule.is_loading = true',
      'LIMIT.has_const_value = true\nLIMIT.const_value = 42\nglobal init cycle check = passed\ndeclarations += required dependency math.add\nmodule.is_loading = false\nresult: semantic HirModule',
      '类型推断只证明 20 + 22 是合法的 int64 表达式；常量求值才真正计算出 42。随后补齐后端会引用的 import 依赖，并结束模块 loading 状态。'
    )
  })
];

const postInferenceInternal = [
  node({ id: 'monomorphize', title: '再次扫描调用点', kind: 'process', inputs: ['semantic HIR'], outputs: ['可能新增 HIR'], pseudocode: 'hir = Monomorphizer().process(hir)', sources: [postInference, firstPassCallSpecialization] }),
  node({ id: 'reresolve', title: '重新名称绑定', kind: 'process', inputs: ['新增 HIR'], outputs: ['resolved_def'], pseudocode: 'resolve_names(hir)', sources: [resolveInfer] }),
  node({
    id: 'reinfer',
    title: '重新类型推断',
    kind: 'process',
    inputs: ['rebound HIR'],
    outputs: ['稳定 semantic HIR'],
    pseudocode: 'infer_types(hir)\nattach_dependency_metadata(hir)',
    sources: [resolveInfer, postInference],
    qa: [
      {
        question: '为什么生成泛型的具体版本后，还要重新做类型推断？',
        answer: '编译器会根据实际类型生成新的具体 HIR 函数，其中可能出现新的调用节点、调用目标和依赖关系。这些节点在第一轮推断时还不存在，泛型模板上的 resolved_type 与 resolved_func 也不能直接代表新版本。因此要先重新绑定名称，再用具体类型选择 overload、检查参数转换与返回类型，并写回 resolved_type 和 resolved_func，才能交给 MIR lowering。'
      }
    ]
  })
];

const typeflowInternal = [
  node({ id: 'gate-mode', title: 'mode == off?', kind: 'decision', inputs: ['gate mode'], outputs: ['跳过', '运行 gate'], pseudocode: 'if mode == "off":\n  return', sources: [typeflowGate] }),
  node({ id: 'run-gate', title: '运行 audit / enforce / apply', kind: 'process', inputs: ['semantic HIR', 'mode'], outputs: ['TypeFlow result'], pseudocode: 'result = run_cy_typeflow_return_gate(hir, mode)', sources: [typeflowGate] }),
  node({ id: 'record-gate', title: '记录 profiler 结果', kind: 'terminal', inputs: ['TypeFlow result'], outputs: ['profiling event'], pseudocode: 'profiler.event(counts, failures, violations, writes)', sources: [typeflowGate] })
];

const mirInternal = [
  node({ id: 'create-lowerer', title: '构造 MirLowerer', kind: 'process', inputs: ['import policy'], outputs: ['lowerer'], pseudocode: 'lowerer = MirLowerer(externalize_imports=...)', sources: [mirBoundary] }),
  node({ id: 'lower-module', title: '进入 module orchestrator', kind: 'process', inputs: ['semantic HIR'], outputs: ['module state'], pseudocode: 'mir = lowerer.lower_module(hir)', sources: [mirEntry] }),
  node({ id: 'lower-functions', title: 'Lower 函数、block 与语句', kind: 'process', inputs: ['resolved HIR nodes'], outputs: ['MIR CFG'], pseudocode: 'for function in hir.functions:\n  lower_blocks_and_instructions(function)', sources: [mirEntry] }),
  node({ id: 'lower-cleanup', title: '显式化 ownership / cleanup / EH', kind: 'terminal', inputs: ['MIR CFG'], outputs: ['完整 MIR module'], pseudocode: 'emit_ownership_ops()\nemit_cleanup_edges()\nemit_zero_cost_eh()', sources: [mirBoundary, mirEntry] })
];

const codegenInternal = [
  node({ id: 'declaration-context', title: '建立声明上下文', kind: 'process', inputs: ['semantic HIR declarations'], outputs: ['CodegenDeclarationContext'], pseudocode: 'decls = collect_class_and_protocol_surface(hir)', sources: [codegenBoundary] }),
  node({ id: 'create-codegen', title: '构造 LLVMCodeGen', kind: 'process', inputs: ['MIR', 'backend', 'declarations'], outputs: ['codegen'], pseudocode: 'codegen = LLVMCodeGen(module_name, backend, decls)', sources: [codegenBoundary] }),
  node({ id: 'emit-declarations', title: '生成类型、全局与函数声明', kind: 'process', inputs: ['MIR module'], outputs: ['LLVM declarations'], pseudocode: 'prepare_types()\nemit_globals()\ndeclare_functions()', sources: [codegenOrder] }),
  node({ id: 'emit-bodies', title: '生成函数体', kind: 'process', inputs: ['MIR functions'], outputs: ['LLVM function bodies'], pseudocode: 'for function in mir.functions:\n  if not function.external:\n    emit_body(function)', sources: [codegenOrder] }),
  node({ id: 'emit-abi', title: '生成 ABI 索引与 EH metadata', kind: 'terminal', inputs: ['LLVM module'], outputs: ['raw LLVM IR'], pseudocode: 'emit_vref_and_type_indexes()\nensure_eh_personalities()\nreturn str(module)', sources: [codegenOrder, llvmOutput] })
];

const optimizeInternal = [
  node({ id: 'optimize-ir', title: '运行 LLVM 优化', kind: 'process', inputs: ['raw LLVM IR', 'opt level'], outputs: ['optimized IR'], pseudocode: 'ir = optimize_ir(raw_ir, opt_level)', sources: [optimizeCommit] }),
  node({ id: 'residual-check', title: '检查禁止残留项', kind: 'decision', inputs: ['optimized IR'], outputs: ['通过', 'CompileError'], pseudocode: 'assert no primitive residual calls\nassert no forbidden invoke / declaration', sources: [optimizeCommit] })
];

const commitInternal = [
  node({ id: 'store-cache', title: '写入共享缓存', kind: 'process', inputs: ['完整 cache key', 'final IR'], outputs: ['cached IR'], pseudocode: 'compiled[key] = final_ir', sources: [optimizeCommit] }),
  node({ id: 'return-ir', title: '返回 LLVM IR', kind: 'terminal', inputs: ['final IR'], outputs: ['str'], pseudocode: 'return final_ir', sources: [optimizeCommit] })
];

export const compilerGuide: CompilerGuide = {
  title: 'Compiler flow',
  pinnedCommit,
  repositoryUrl: 'https://github.com/bowen-xu/cy-lang',
  nodes: [
    node({ id: 'source-input', code: '00', title: '源文件 + 编译选项', kind: 'start', inputs: ['filepath', 'compile options'], outputs: ['compile request'], pseudocode: 'compile_file(filepath, options) -> LLVM IR', sources: [compileContract] }),
    node({ id: 'normalize-cache', code: '01', title: '规范化配置 / 构造缓存键', kind: 'process', inputs: ['compile request'], outputs: ['normalized config', 'cache key'], pseudocode: 'normalize inputs\nkey = build_cache_key(inputs)', sources: [cacheStage], internalNodes: normalizeInternal }),
    node({ id: 'cache-decision', code: '02', title: '缓存命中？', kind: 'decision', inputs: ['cache key'], outputs: ['yes', 'no'], pseudocode: 'if key in compiled:\n  return compiled[key]', sources: [cacheStage] }),
    node({ id: 'cache-hit-return', code: '02a', title: '返回缓存 IR', kind: 'terminal', inputs: ['cached IR'], outputs: ['LLVM IR'], pseudocode: 'return cached_ir', sources: [cacheStage] }),
    node({ id: 'semantic-hir', code: '03', title: '加载 semantic HIR', kind: 'process', inputs: ['source', 'import environment'], outputs: ['semantic HIR'], pseudocode: 'hir = load_semantic_hir(filepath, compiled, search_paths)', sources: [semanticCall, semanticLoader], internalNodes: semanticInternal }),
    node({
      id: 'post-inference',
      code: '04',
      title: '后置扫描并重建 HIR 语义',
      kind: 'process',
      inputs: ['semantic HIR'],
      outputs: ['稳定 semantic HIR'],
      pseudocode: 'hir = monomorphize(hir)\nhir = resolve_then_infer(hir)',
      sources: [postInference, resolveInfer, firstPassCallSpecialization, moduleInferenceOrder],
      internalNodes: postInferenceInternal,
      qa: [
        {
          question: '之前生成的 HIR 不能确定最终类型吗？为什么还要做类型推断？',
          answer: '可以确定。第一轮 TypeInferrer 在分析调用点时，已经会立即生成并推断普通泛型、变参、关键字参数和约束参数对应的具体函数；模块编排结束前还会把待处理实例全部推断并追加到 HIR。因此第 04 步不是因为第一轮缺少表达能力，而是一个独立保留的后置扫描与防御性语义重建边界。只有这个扫描真的新增或改写 HIR 时，后面的名称绑定和类型推断才带来新的语义结果；没有变化时，它们主要是在重复确认不变量。'
        },
        {
          question: '为什么不在第一轮就生成并推断这些节点？',
          answer: '可以，而且正常编译主线已经这样做。以 print(1, 2.0) 为例，第一轮调用推断就会生成并推断固定参数版本，ModuleInferenceOrchestrator 随后把它加入模块；不能再把它当作第 04 步存在的理由。当前后置 Monomorphizer 是与 TypeInferrer 内具体化逻辑并存的第二条扫描路径，也兼容独立调用和测试构造的半成品 HIR。它提供了保守的全模块收尾，但在正常主线上存在重复职责。更直接的设计是让一套具体化服务维护工作队列：每生成一个新函数便立即完成名称绑定和类型推断，直到没有新实例，再取消这次全模块重跑；项目计划也已把“合并 inference 与 post-inference 的 specialization 规则”列为待完成项。'
        }
      ]
    }),
    node({ id: 'typeflow-gate', code: '05', title: 'TypeFlow gate（可选）', kind: 'process', inputs: ['semantic HIR', 'gate mode'], outputs: ['verified / updated HIR'], pseudocode: 'run_typeflow_return_gate(hir, mode)', sources: [typeflowGate], internalNodes: typeflowInternal }),
    node({ id: 'mir-lowering', code: '06', title: 'HIR → MIR', kind: 'process', inputs: ['stable semantic HIR'], outputs: ['MIR module'], pseudocode: 'mir = MirLowerer(...).lower_module(hir)', sources: [mirBoundary, mirEntry], internalNodes: mirInternal }),
    node({ id: 'llvm-codegen', code: '07', title: 'MIR → LLVM IR', kind: 'process', inputs: ['MIR', 'declaration context'], outputs: ['raw LLVM IR'], pseudocode: 'raw_ir = LLVMCodeGen(...).generate(mir)', sources: [codegenBoundary, codegenOrder, llvmOutput], internalNodes: codegenInternal }),
    node({ id: 'optimize-validate', code: '08', title: '优化 / residual check', kind: 'process', inputs: ['raw LLVM IR', 'opt level'], outputs: ['validated LLVM IR'], pseudocode: 'final_ir = optimize_ir(raw_ir)\ncheck_residuals(final_ir)', sources: [optimizeCommit], internalNodes: optimizeInternal }),
    node({ id: 'cache-commit', code: '09', title: '写缓存 / 返回 IR', kind: 'terminal', inputs: ['validated LLVM IR'], outputs: ['LLVM IR'], pseudocode: 'compiled[key] = final_ir\nreturn final_ir', sources: [optimizeCommit], internalNodes: commitInternal })
  ]
};

export function findCompilerNode(stageId: string): CompilerFlowNode | undefined {
  const findNode = (nodes: CompilerFlowNode[]): CompilerFlowNode | undefined => {
    for (const item of nodes) {
      if (item.id === stageId) {
        return item;
      }
      const nested = findNode(item.internalNodes ?? []);
      if (nested) {
        return nested;
      }
    }
    return undefined;
  };

  return findNode(compilerGuide.nodes);
}

export function findCompilerNodeParent(stageId: string): CompilerFlowNode | undefined {
  const findParent = (
    nodes: CompilerFlowNode[],
    parent?: CompilerFlowNode
  ): CompilerFlowNode | undefined => {
    for (const item of nodes) {
      if (item.id === stageId) {
        return parent;
      }
      const nestedParent = findParent(item.internalNodes ?? [], item);
      if (nestedParent) {
        return nestedParent;
      }
    }
    return undefined;
  };

  return findParent(compilerGuide.nodes);
}
